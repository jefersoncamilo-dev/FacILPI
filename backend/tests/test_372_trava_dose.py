"""Pós-QA E1.3/E1.4/E1.5 (#372): trava na dose, cuidado fora de hora e Corrigir doses.

- Quantidade diferente da prescrita pede justificativa (P4: alertar).
- Janela de tolerância é parâmetro por ILPI sem padrão (P5): sem configurar, a
  dose segue com um clique; configurada, registro fora dela pede justificativa.
- Cuidado de um dia local futuro não pode ser registrado hoje (E1.4).
- A listagem de administrações traz horário previsto, dose prescrita e se o
  estorno anulou a dose (sem substituto).
"""
import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.infrastructure import models as m

from . import test_c5_medicacao as c5
from . import test_d2_rotina as d2
from .fuso_teste import fuso_de_manha
from .test_c5_medicacao import ADM, NOW, _chain, _outcome, _post, c5_db, clock  # noqa: F401
from .test_c5_medicacao_migration import c5_migration_db  # noqa: F401
from .test_d2_rotina import rotina_db  # noqa: F401


async def _janela(db, ilpi_id, **valores):
    params = await db.get(m.ParametrosIlpi, ilpi_id)
    if params is None:
        params = m.ParametrosIlpi(ilpi_id=ilpi_id)
        db.add(params)
    for k, v in valores.items():
        setattr(params, k, v)
    await db.commit()


def test_quantidade_diferente_exige_justificativa_e_fica_no_registro(c5_db, clock):
    async def scenario(client, db):
        _, _, _, headers, _, _, doses = await _chain(client, db)
        clock[0] = NOW + timedelta(minutes=2)
        r = await client.post(ADM, headers=headers, json=_outcome(doses[0], quantidade_realizada="2"))
        assert r.status_code == 409, r.text
        detalhe = r.json()["detail"]
        assert detalhe["code"] == "REGISTRO_DIVERGENTE"
        assert [d["chave"] for d in detalhe["divergencias"]] == ["quantidade"]
        assert "2 comprimido" in detalhe["divergencias"][0]["texto"] and "(1 comprimido)" in detalhe["divergencias"][0]["texto"]
        # Só espaços não vale como justificativa.
        r = await client.post(ADM, headers=headers, json=_outcome(
            doses[0], quantidade_realizada="2", justificativa_divergencia="   "))
        assert r.status_code in (409, 422), r.text
        admin = await _post(client, ADM, headers, _outcome(
            doses[0], quantidade_realizada="2", justificativa_divergencia="Médico autorizou dose dobrada"))
        assert admin["divergencias"] == ["quantidade"]
        assert admin["justificativa_divergencia"] == "Médico autorizou dose dobrada"
        auditoria = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.registro_id == admin["id"], m.Auditoria.acao.like("%registrar")))).all()
        assert auditoria and "Médico autorizou dose dobrada" in str(auditoria[-1].valores_posteriores)
        # Segunda administração do mesmo horário continua bloqueada.
        r = await client.post(ADM, headers=headers, json=_outcome(doses[0], justificativa_divergencia="x"))
        assert r.status_code == 409 and r.json()["detail"]["code"] == "MEDICACAO_CONFLICT"
    asyncio.run(c5.h._with_client(c5_db, scenario))


def test_janela_nao_configurada_mantem_um_clique_e_configurada_pede_justificativa(c5_db, clock):
    async def scenario(client, db):
        ilpi, _, _, headers, _, _, doses = await _chain(client, db)
        amanha = doses[1]  # 12:01 UTC do dia seguinte
        previsto = datetime.fromisoformat(amanha["previsto_em"].replace("Z", "+00:00"))
        clock[0] = previsto - timedelta(hours=3)
        tres_horas_antes = {"ocorrido_em": clock[0].isoformat()}
        # Sem janela (P5 sem valor): dose na quantidade prescrita segue com um clique.
        admin = await _post(client, ADM, headers, _outcome(doses[0], ocorrido_em=(NOW + timedelta(minutes=2)).isoformat()))
        assert admin["divergencias"] is None
        await _janela(db, ilpi.id, janela_dose_antes_min=60, janela_dose_depois_min=60)
        r = await client.post(ADM, headers=headers, json=_outcome(amanha, **tres_horas_antes))
        assert r.status_code == 409, r.text
        assert [d["chave"] for d in r.json()["detail"]["divergencias"]] == ["antecipada"]
        # 3 h antes e quantidade 2: as duas divergências aparecem juntas.
        r = await client.post(ADM, headers=headers, json=_outcome(amanha, quantidade_realizada="2", **tres_horas_antes))
        assert [d["chave"] for d in r.json()["detail"]["divergencias"]] == ["quantidade", "antecipada"]
        admin = await _post(client, ADM, headers, _outcome(amanha, justificativa_divergencia="Saída para exame", **tres_horas_antes))
        assert admin["divergencias"] == ["antecipada"]
        # Previsto, administrado e registrado ficam separados.
        assert admin["ocorrido_em"] != amanha["previsto_em"]
        assert "registrado_em" in admin
    asyncio.run(c5.h._with_client(c5_db, scenario))


def test_listagem_mostra_previsto_dose_e_anulada(c5_db, clock):
    async def scenario(client, db):
        _, _, _, headers, _, _, doses = await _chain(client, db)
        clock[0] = NOW + timedelta(minutes=2)
        a = await _post(client, ADM, headers, _outcome(doses[0]))
        # Anular (estorno sem substituto) e corrigir (com substituto).
        r = await client.post(ADM + a["id"] + "/estornar", headers=headers, json={"motivo": "Registrado no residente errado"})
        assert r.status_code == 200, r.text
        lista = (await client.get(ADM, headers=headers, params={"dose_prevista_id": doses[0]["id"]})).json()
        anulada = next(x for x in lista if x["id"] == a["id"])
        assert anulada["anulada"] is True
        assert anulada["previsto_em"].startswith(doses[0]["previsto_em"][:16])
        assert anulada["dose_prescrita"] == "1" and anulada["unidade"] == "comprimido"
        c = await _post(client, ADM, headers, _outcome(doses[0]))
        r = await client.post(ADM + c["id"] + "/estornar", headers=headers, json={
            "motivo": "Quantidade errada", "substituto": {"resultado": "administrada", "ocorrido_em": c["ocorrido_em"],
                                                          "quantidade_realizada": "0.5"}})
        assert r.status_code == 200, r.text
        lista = {x["id"]: x for x in (await client.get(ADM, headers=headers, params={"dose_prevista_id": doses[0]["id"]})).json()}
        assert lista[c["id"]]["anulada"] is False
    asyncio.run(c5.h._with_client(c5_db, scenario))


async def _cuidado(client, db, fuso):
    ilpi = d2._new_institution()
    ilpi.fuso_horario = fuso
    user = await d2._create_ilpi_user(db, ilpi, permissions=d2.PAIS6 | d2.D2_ALL)
    rev = await d2._create_funcionario(db, ilpi)
    res = await d2._create_residente(db, ilpi.id)
    await db.commit()
    h = d2._headers(user, ilpi_id=ilpi.id)
    pid, iid = await d2._setup_pais_vigente(client, h, res.id, rev.id, db=db)
    r = await client.post("/api/programacoes-cuidado/", json=d2._prog_payload(pid, iid), headers=h)
    assert r.status_code == 201, r.text
    ocorrencias = (await client.get("/api/ocorrencias-cuidado/", params={"programacao_id": r.json()["id"]}, headers=h)).json()
    return ilpi, h, sorted(ocorrencias, key=lambda o: o["previsto_em"])


def test_cuidado_de_outro_dia_nao_vira_feito_hoje_e_janela_pede_justificativa(rotina_db):
    async def op(client, db):
        fuso = fuso_de_manha()
        ilpi, h, ocorrencias = await _cuidado(client, db, fuso)
        zona = ZoneInfo(fuso)
        agora = datetime.now(timezone.utc)
        hoje = agora.astimezone(zona).date()
        dia = lambda o: datetime.fromisoformat(o["previsto_em"].replace("Z", "+00:00")).astimezone(zona).date()
        amanha = next(o for o in ocorrencias if dia(o) > hoje)
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": amanha["id"], "resultado": "executada", "ocorrido_em": agora.isoformat()})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "REGISTRO_OUTRO_DIA", r.text
        assert "não pode ser registrado como feito hoje" in r.json()["detail"]["message"]
        # Item de hoje (08:00, agora 06:xx) sem janela: aceito como hoje.
        de_hoje = [o for o in ocorrencias if dia(o) == hoje]
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": de_hoje[0]["id"], "resultado": "executada", "ocorrido_em": agora.isoformat()})
        assert r.status_code == 201, r.text
        assert r.json()["divergencias"] is None
        # Com janela de 30 min antes: as 20:00 de hoje registradas às 06:xx pedem justificativa.
        await _janela(db, ilpi.id, janela_cuidado_antes_min=30)
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": de_hoje[1]["id"], "resultado": "executada", "ocorrido_em": agora.isoformat()})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "REGISTRO_DIVERGENTE", r.text
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": de_hoje[1]["id"], "resultado": "executada", "ocorrido_em": agora.isoformat(),
            "justificativa_divergencia": "Residente vai sair à tarde"})
        assert r.status_code == 201, r.text
        assert r.json()["divergencias"] == ["antecipada"]
    asyncio.run(d2._with_client(rotina_db, op))


def test_configuracao_aceita_e_valida_a_janela(c5_db):
    async def scenario(client, db):
        ilpi = c5.h._new_institution("ILPI janela")
        user = await c5.h._create_ilpi_user(db, ilpi, permissions={"configuracoes:ler", "configuracoes:atualizar"},
                                            profile_key="cfg", nome="Gestor janela")
        await db.commit()
        headers = c5.h._auth_headers(user, scope="ilpi", ilpi_id=ilpi.id)
        r = await client.get("/api/configuracoes/", headers=headers)
        assert r.status_code == 200 and r.json()["janela_dose_antes_min"] is None
        r = await client.put("/api/configuracoes/", headers=headers, json={"janela_dose_antes_min": 30, "janela_cuidado_depois_min": 60})
        assert r.status_code == 200, r.text
        assert r.json()["janela_dose_antes_min"] == 30 and r.json()["janela_cuidado_depois_min"] == 60
        assert (await client.put("/api/configuracoes/", headers=headers, json={"janela_dose_antes_min": -1})).status_code == 422
        r = await client.put("/api/configuracoes/", headers=headers, json={"janela_dose_antes_min": None})
        assert r.status_code == 200 and r.json()["janela_dose_antes_min"] is None
    asyncio.run(c5.h._with_client(c5_db, scenario))
