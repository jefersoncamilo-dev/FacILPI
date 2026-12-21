"""Sprint 6 (S6.3, #465): balanço hídrico de 24 h.

Registro append-only (estorno com substituto), período de 24 h a partir da hora
da ILPI, fechamento com foto dos totais só depois do fim, período fechado imutável
(409) e reaberto só pelo estorno do fechamento. Sem faixa nem alerta.
Tenant/autor/quem fecha da sessão; 404 cross-tenant; auditoria de toda mutação."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.application import balanco_hidrico as bh
from src.application.saida_residente import SITUACOES_SAIDA
from src.infrastructure import models as m

from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d2_rotina import _create_ilpi_user, _create_residente, _headers, _new_institution, _with_client, rotina_db  # noqa: F401

TODAS = {"balanco_hidrico:ler", "balanco_hidrico:registrar", "balanco_hidrico:corrigir", "balanco_hidrico:fechar"}
SP = ZoneInfo("America/Sao_Paulo")


def _iso(dt):
    return dt.isoformat()


async def _cenario(db, *, permissoes=TODAS, hora_inicio=None):
    """ILPI em São Paulo; por padrão a hora de início fica 12 h atrás de agora, então o período
    em curso vai até daqui a ~12 h e as 12 h finais do anterior ainda cabem na janela de 24 h."""
    ilpi = _new_institution("ILPI S6.3")
    ilpi.fuso_horario = "America/Sao_Paulo"
    enf = await _create_ilpi_user(db, ilpi, permissions=permissoes, profile_key="enf-s63")
    res = await _create_residente(db, ilpi.id)
    hora = (datetime.now(timezone.utc).astimezone(SP).hour + 12) % 24 if hora_inicio is None else hora_inicio
    db.add(m.ParametrosIlpi(ilpi_id=ilpi.id, balanco_hidrico_hora_inicio=hora))
    await db.commit()
    return ilpi, enf, res, hora


def _reg(res_id, tipo="entrada", via="oral", volume=200, *, horas_atras=1.0, **extra):
    corpo = {"residente_id": res_id, "tipo": tipo, "via": via, "volume_ml": volume,
             "ocorrido_em": _iso(datetime.now(timezone.utc) - timedelta(hours=horas_atras))}
    corpo.update(extra)
    return corpo


# ---- regras puras ----

def test_periodo_dia_e_turno():
    inicio, fim = bh.periodo(date(2026, 12, 17), 7, SP)
    assert (inicio, fim) == (datetime(2026, 12, 17, 10, tzinfo=timezone.utc), datetime(2026, 12, 18, 10, tzinfo=timezone.utc))
    antes_das_7 = datetime(2026, 12, 18, 6, 59, tzinfo=SP)
    assert bh.dia_do_instante(antes_das_7, 7, SP) == date(2026, 12, 17)
    assert bh.dia_do_instante(datetime(2026, 12, 18, 7, 0, tzinfo=SP), 7, SP) == date(2026, 12, 18)
    assert [bh.turno(datetime(2026, 12, 18, h, tzinfo=SP), SP) for h in (7, 12, 13, 18, 19, 23, 3)] == [
        "manha", "manha", "tarde", "tarde", "noite", "noite", "noite"]
    t = bh.totalizar([m.BalancoHidricoRegistro(tipo="entrada", volume_ml=300, sem_medida=False),
                      m.BalancoHidricoRegistro(tipo="saida", volume_ml=120, sem_medida=False),
                      m.BalancoHidricoRegistro(tipo="saida", volume_ml=None, sem_medida=True)])
    assert (t.entrada_ml, t.saida_ml, t.saldo_ml, t.registros, t.saidas_sem_medida) == (300, 120, 180, 3, 1)


@pytest.mark.parametrize("corpo, trecho", [
    ({"tipo": "entrada", "via": "diurese", "volume_ml": 100}, "via"),
    ({"tipo": "saida", "via": "oral", "volume_ml": 100}, "via"),
    ({"tipo": "entrada", "via": "oral", "volume_ml": 0}, "volume"),
    ({"tipo": "entrada", "via": "oral", "volume_ml": 5001}, "volume"),
    ({"tipo": "entrada", "via": "oral"}, "volume"),
    ({"tipo": "entrada", "via": "oral", "sem_medida": True}, "Só a saída"),
    ({"tipo": "saida", "via": "diurese", "sem_medida": True, "volume_ml": 100}, "Sem medida"),
    ({"tipo": "entrada", "via": "oral", "medida": "Copo", "volume_ml": 200}, "não os dois"),
    ({"tipo": "saida", "via": "diurese", "sem_medida": True, "medida": "Copo"}, "Sem medida"),
])
def test_contrato_do_registro(corpo, trecho):
    with pytest.raises(ValueError) as erro:
        bh.RegistroCreate(residente_id="x", ocorrido_em=datetime.now(timezone.utc), **corpo)
    assert trecho in str(erro.value)


# ---- API ----

def test_registrar_consolidar_e_corrigir(rotina_db):
    async def op(client, db):
        ilpi, enf, res, hora = await _cenario(db)
        h = _headers(enf, ilpi_id=ilpi.id)
        ids = []
        for corpo in (_reg(res.id, volume=300, horas_atras=3), _reg(res.id, via="enteral", volume=150, horas_atras=2),
                      _reg(res.id, "saida", "diurese", 250, horas_atras=1),
                      {**_reg(res.id, "saida", "diurese", None, horas_atras=0.5), "sem_medida": True}):
            r = await client.post("/api/balanco-hidrico/registros", json=corpo, headers=h)
            assert r.status_code == 201, r.text
            assert r.json()["autor_id"] == enf.id
            ids.append(r.json()["id"])

        c = (await client.get(f"/api/balanco-hidrico/residentes/{res.id}", headers=h)).json()
        assert c["hora_inicio"] == hora and c["aberto"] is True and c["pode_fechar"] is False
        assert c["totais"] == {"entrada_ml": 450, "saida_ml": 250, "saldo_ml": 200, "registros": 4, "saidas_sem_medida": 1}
        assert {v["chave"]: v["entrada_ml"] for v in c["por_via"] if v["chave"].startswith("entrada")} == {
            "entrada:oral": 300, "entrada:enteral": 150}
        assert sum(t["entrada_ml"] for t in c["por_turno"]) == 450
        assert c["fechamento"] is None and len(c["registros"]) == 4

        # Correção: estorno com substituto (o original fica, marcado).
        r = await client.post(f"/api/balanco-hidrico/registros/{ids[0]}/estornar", headers=h, json={
            "motivo": "Volume digitado errado", "substituto": _reg(res.id, volume=200, horas_atras=3)})
        assert r.status_code == 200, r.text
        assert r.json()["estornado_em"] and r.json()["substituto"]["substitui_id"] == ids[0]
        assert (await client.post(f"/api/balanco-hidrico/registros/{ids[0]}/estornar", headers=h,
                                  json={"motivo": "de novo"})).status_code == 409
        c = (await client.get(f"/api/balanco-hidrico/residentes/{res.id}", headers=h)).json()
        assert c["totais"]["entrada_ml"] == 350 and len(c["registros"]) == 5
        assert sum(1 for x in c["registros"] if x["estornado_em"]) == 1

        acoes = set((await db.scalars(select(m.Auditoria.acao).where(m.Auditoria.ilpi_id == ilpi.id))).all())
        assert {"balanco_hidrico_registros.registrar", "balanco_hidrico_registros.estornar"} <= acoes
    asyncio.run(_with_client(rotina_db, op))


def test_instante_e_payload(rotina_db):
    async def op(client, db):
        ilpi, enf, res, _ = await _cenario(db)
        h = _headers(enf, ilpi_id=ilpi.id)
        for corpo in (_reg(res.id, horas_atras=-0.5), _reg(res.id, horas_atras=25),
                      _reg(res.id, autor_id=enf.id), _reg(res.id, ilpi_id=ilpi.id), _reg(res.id, via="soro")):
            r = await client.post("/api/balanco-hidrico/registros", json=corpo, headers=h)
            assert r.status_code == 422, (corpo, r.text)
        res.situacao = SITUACOES_SAIDA[0]
        await db.commit()
        assert (await client.post("/api/balanco-hidrico/registros", json=_reg(res.id), headers=h)).status_code == 409
    asyncio.run(_with_client(rotina_db, op))


def test_fechamento_periodo_fechado_e_reabertura(rotina_db):
    async def op(client, db):
        ilpi, enf, res, hora = await _cenario(db)
        h = _headers(enf, ilpi_id=ilpi.id)
        hoje = bh.dia_do_instante(datetime.now(timezone.utc), hora, SP)
        ontem = hoje - timedelta(days=1)
        # 13 h atrás cai no período anterior (o atual começou ~12 h atrás).
        for corpo in (_reg(res.id, volume=500, horas_atras=13), _reg(res.id, "saida", "diurese", 300, horas_atras=14),
                      {**_reg(res.id, "saida", "evacuacao", None, horas_atras=15), "sem_medida": True}):
            assert (await client.post("/api/balanco-hidrico/registros", json=corpo, headers=h)).status_code == 201
        r_atual = await client.post("/api/balanco-hidrico/registros", json=_reg(res.id, volume=100, horas_atras=1), headers=h)
        assert r_atual.status_code == 201

        r = await client.post("/api/balanco-hidrico/fechamentos", json={"residente_id": res.id, "dia": hoje.isoformat()}, headers=h)
        assert r.status_code == 409, r.text  # período em curso
        r = await client.post("/api/balanco-hidrico/fechamentos", headers=h,
                              json={"residente_id": res.id, "dia": ontem.isoformat(), "observacao": "Conferido"})
        assert r.status_code == 201, r.text
        f = r.json()
        assert (f["total_entrada_ml"], f["total_saida_ml"], f["saldo_ml"], f["registros"], f["saidas_sem_medida"]) == (
            500, 300, 200, 3, 1)
        assert f["fechado_por"] == enf.id
        c = (await client.get(f"/api/balanco-hidrico/residentes/{res.id}", params={"dia": ontem.isoformat()}, headers=h)).json()
        assert c["fechamento"]["id"] == f["id"] and c["pode_fechar"] is False
        # A foto bate com o recálculo dos registros vigentes.
        assert (c["totais"]["entrada_ml"], c["totais"]["saida_ml"], c["totais"]["registros"]) == (500, 300, 3)

        assert (await client.post("/api/balanco-hidrico/fechamentos", headers=h,
                                  json={"residente_id": res.id, "dia": ontem.isoformat()})).status_code == 409
        assert (await client.post("/api/balanco-hidrico/registros", json=_reg(res.id, horas_atras=16), headers=h)).status_code == 409
        antigo = next(x for x in c["registros"] if x["volume_ml"] == 500)
        assert (await client.post(f"/api/balanco-hidrico/registros/{antigo['id']}/estornar", headers=h,
                                  json={"motivo": "Errado"})).status_code == 409
        # O período atual segue aberto.
        assert (await client.post(f"/api/balanco-hidrico/registros/{r_atual.json()['id']}/estornar", headers=h,
                                  json={"motivo": "Duplicado"})).status_code == 200

        # Reabrir: estornar o fechamento, corrigir e fechar de novo.
        r = await client.post(f"/api/balanco-hidrico/fechamentos/{f['id']}/estornar", headers=h, json={"motivo": "Faltou registro"})
        assert r.status_code == 200 and r.json()["estornado_em"], r.text
        assert (await client.post("/api/balanco-hidrico/registros", json=_reg(res.id, volume=100, horas_atras=16), headers=h)).status_code == 201
        r = await client.post("/api/balanco-hidrico/fechamentos", json={"residente_id": res.id, "dia": ontem.isoformat()}, headers=h)
        assert r.status_code == 201 and r.json()["total_entrada_ml"] == 600, r.text
        historico = (await client.get(f"/api/balanco-hidrico/residentes/{res.id}/fechamentos", headers=h)).json()
        assert [x["estornado_em"] is None for x in historico] == [True, False]

        acoes = set((await db.scalars(select(m.Auditoria.acao).where(m.Auditoria.ilpi_id == ilpi.id))).all())
        assert {"balanco_hidrico_fechamentos.fechar", "balanco_hidrico_fechamentos.estornar"} <= acoes

        prontuario = await client.get(f"/api/residentes/{res.id}/prontuario", params={"origem": "balanco_hidrico"}, headers=h)
        assert prontuario.status_code == 200, prontuario.text
        resumos = [e["resumo"] for e in prontuario.json()["items"]]
        assert any("entrada 600 mL" in t and "saldo" in t for t in resumos), resumos
    asyncio.run(_with_client(rotina_db, op))


def test_um_fechamento_vigente_por_periodo_no_banco(rotina_db):
    async def op(client, db):
        ilpi, enf, res, _ = await _cenario(db)
        inicio = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)

        def novo():
            return m.BalancoHidricoFechamento(
                ilpi_id=ilpi.id, residente_id=res.id, periodo_inicio=inicio, periodo_fim=inicio + timedelta(days=1),
                total_entrada_ml=0, total_saida_ml=0, saldo_ml=0, registros=0, saidas_sem_medida=0,
                fechado_por=enf.id, fechado_em=datetime.now(timezone.utc))
        db.add(novo())
        await db.commit()
        db.add(novo())
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
    asyncio.run(_with_client(rotina_db, op))


def test_rbac_e_cross_tenant(rotina_db):
    async def op(client, db):
        ilpi, enf, res, hora = await _cenario(db)
        cuidador = await _create_ilpi_user(db, ilpi, permissions={"balanco_hidrico:ler", "balanco_hidrico:registrar"},
                                           profile_key="cuid-s63")
        sem_leitura = await _create_ilpi_user(db, ilpi, permissions={"plantao:ler"}, profile_key="nada-s63")
        await db.commit()
        h, hc = _headers(enf, ilpi_id=ilpi.id), _headers(cuidador, ilpi_id=ilpi.id)
        r = await client.post("/api/balanco-hidrico/registros", json=_reg(res.id), headers=hc)
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        assert (await client.post(f"/api/balanco-hidrico/registros/{rid}/estornar", headers=hc, json={"motivo": "x"})).status_code == 403
        ontem = (bh.dia_do_instante(datetime.now(timezone.utc), hora, SP) - timedelta(days=1)).isoformat()
        assert (await client.post("/api/balanco-hidrico/fechamentos", headers=hc,
                                  json={"residente_id": res.id, "dia": ontem})).status_code == 403
        assert (await client.get(f"/api/balanco-hidrico/residentes/{res.id}",
                                 headers=_headers(sem_leitura, ilpi_id=ilpi.id))).status_code == 403

        f = await client.post("/api/balanco-hidrico/fechamentos", headers=h, json={"residente_id": res.id, "dia": ontem})
        assert f.status_code == 201, f.text

        outra = _new_institution("Outra S6.3")
        intruso = await _create_ilpi_user(db, outra, permissions=TODAS, profile_key="enf-outra")
        await db.commit()
        hi = _headers(intruso, ilpi_id=outra.id)
        assert (await client.get(f"/api/balanco-hidrico/residentes/{res.id}", headers=hi)).status_code == 404
        assert (await client.get(f"/api/balanco-hidrico/residentes/{res.id}/fechamentos", headers=hi)).status_code == 404
        assert (await client.post("/api/balanco-hidrico/registros", json=_reg(res.id), headers=hi)).status_code == 404
        assert (await client.post(f"/api/balanco-hidrico/registros/{rid}/estornar", headers=hi, json={"motivo": "x"})).status_code == 404
        assert (await client.post("/api/balanco-hidrico/fechamentos", headers=hi,
                                  json={"residente_id": res.id, "dia": ontem})).status_code == 404
        assert (await client.post(f"/api/balanco-hidrico/fechamentos/{f.json()['id']}/estornar", headers=hi,
                                  json={"motivo": "x"})).status_code == 404
    asyncio.run(_with_client(rotina_db, op))


def test_hora_de_inicio_nas_configuracoes(rotina_db):
    async def op(client, db):
        ilpi = _new_institution("ILPI S6.3 config")
        adm = await _create_ilpi_user(db, ilpi, permissions={"configuracoes:ler", "configuracoes:atualizar"}, profile_key="cfg")
        await db.commit()
        h = _headers(adm, ilpi_id=ilpi.id)
        assert (await client.get("/api/configuracoes/", headers=h)).json()["balanco_hidrico_hora_inicio"] is None
        assert (await client.put("/api/configuracoes/", json={"balanco_hidrico_hora_inicio": 24}, headers=h)).status_code == 422
        r = await client.put("/api/configuracoes/", json={"balanco_hidrico_hora_inicio": 6}, headers=h)
        assert r.status_code == 200 and r.json()["balanco_hidrico_hora_inicio"] == 6, r.text
        assert await bh.hora_inicio(db, ilpi.id) == 6
    asyncio.run(_with_client(rotina_db, op))


def test_medidas_rapidas(rotina_db):
    """Decisão do PO de 18/12: medida da ILPI (copo, xícara) com volume configurado, ou mL manual."""
    async def op(client, db):
        ilpi, enf, res, _ = await _cenario(db)
        adm = await _create_ilpi_user(db, ilpi, permissions={"configuracoes:ler", "configuracoes:atualizar"},
                                      profile_key="cfg-s63")
        await db.commit()
        h, h_adm = _headers(enf, ilpi_id=ilpi.id), _headers(adm, ilpi_id=ilpi.id)
        put = lambda corpo: client.put("/api/configuracoes/", json={"balanco_hidrico_medidas": corpo}, headers=h_adm)
        assert (await put([{"nome": "Copo", "volume_ml": 200}, {"nome": "copo", "volume_ml": 250}])).status_code == 422
        assert (await put([{"nome": "Copo", "volume_ml": 0}])).status_code == 422
        assert (await put([{"nome": "Copo", "volume_ml": 5001}])).status_code == 422
        r = await put([{"nome": " Copo ", "volume_ml": 200}, {"nome": "Xícara", "volume_ml": 150}])
        assert r.status_code == 200, r.text
        assert r.json()["balanco_hidrico_medidas"] == [{"nome": "Copo", "volume_ml": 200}, {"nome": "Xícara", "volume_ml": 150}]

        # Quem lê o balanço recebe as medidas junto, sem precisar ler Configurações.
        c = (await client.get(f"/api/balanco-hidrico/residentes/{res.id}", headers=h)).json()
        assert [x["nome"] for x in c["medidas"]] == ["Copo", "Xícara"]

        corpo = _reg(res.id, volume=None)
        corpo["medida"] = "copo"
        r = await client.post("/api/balanco-hidrico/registros", json=corpo, headers=h)
        assert r.status_code == 201, r.text
        assert (r.json()["volume_ml"], r.json()["medida"]) == (200, "Copo")
        corpo["medida"] = "Garrafa"
        r = await client.post("/api/balanco-hidrico/registros", json=corpo, headers=h)
        assert r.status_code == 422 and "não está configurada" in r.text

        # Mudar a medida depois não altera o que já foi registrado (foto do ato).
        assert (await put([{"nome": "Copo", "volume_ml": 250}])).status_code == 200
        c = (await client.get(f"/api/balanco-hidrico/residentes/{res.id}", headers=h)).json()
        assert c["totais"]["entrada_ml"] == 200 and c["registros"][0]["medida"] == "Copo"
        # Lista vazia = nenhuma medida.
        assert (await put([])).json()["balanco_hidrico_medidas"] is None
    asyncio.run(_with_client(rotina_db, op))


def test_migration_upgrade_downgrade(migration_db):
    from .test_d3_admissao_migration import _migrate
    # 065 fica logo depois da 064_ficha_transferencia (#439): o downgrade desfaz so a 065.
    _migrate(migration_db, "065_balanco_hidrico")
    _migrate(migration_db, "064_ficha_transferencia", command="downgrade")
    _migrate(migration_db, "065_balanco_hidrico")
