"""#435 (Fase B, M2): administração "se necessário" (SOS) sob demanda.

Aceite (D10 a D13):
- a dose do SOS nasce com a administração, na mesma transação, com o motivo;
- intervalo mínimo, máximo em 24 h e quantidade pedem justificativa e não bloqueiam;
  a janela de horário (048) não se aplica ao SOS;
- resultados só `administrada` e `recusada`;
- estorno sem substituto cancela a dose; com substituto, a dose fica;
- a dose sob demanda nunca é pendente: alertas, plantão, passagem e portal a ignoram;
- quem não tem `administracoes:criar` recebe 403; outra ILPI, 404;
- o resumo do SOS na prescrição diz o último registro e "pode a partir de".
"""

import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update

from src.application import alertas, passagem
from src.application.tempo import zona
from src.infrastructure import models as m
from . import test_fase5a3b_sinais_vitais_rbac_tenant as h
from .banco_modelo import migrar_de_modelo
from .test_c5_medicacao import (ADM, DOSE, MED, NOW, PRE, _post, _prescription, _schedule, _setup,  # noqa: F401
                                c5_db, c5_head_db, clock)
from .test_c5_medicacao_migration import KEYS, _migrate, _url, c5_migration_db  # noqa: F401

SOB = ADM + "sob-demanda"
SOS = {"tipo_posologia": "se_necessario", "sos_indicacao": "Dor", "sos_intervalo_minimo_min": 360,
       "sos_max_doses_24h": 3}


def _ativacao():
    corpo = _schedule()
    corpo.pop("horarios")
    return corpo


def _em(minutos):
    return (NOW + timedelta(minutes=minutos)).isoformat()


def _dar(prescricao, minutos, **campos):
    return {"prescricao_id": prescricao["id"], "resultado": "administrada", "ocorrido_em": _em(minutos),
            "quantidade_realizada": "1", "motivo": "Queixa de dor", **campos}


async def _sos(client, db, clock, permissions=None, **prescricao):
    """SOS ativo às 12:00; o relógio vai para 12:00 + 1 dia, para registrar no passado recente."""
    ilpi, user, resident, headers = await _setup(db, permissions)
    medicine = await _post(client, MED, headers, {"nome": "Paracetamol", "unidade": "comprimido"})
    row = await _post(client, PRE, headers, _prescription(resident, medicine, **{**SOS, **prescricao}))
    row = await _post(client, PRE + row["id"] + "/ativar", headers, _ativacao(), 200)
    clock[0] = NOW + timedelta(days=1)
    return SimpleNamespace(ilpi=ilpi, user=user, resident=resident, headers=headers, medicine=medicine, row=row)


async def _dose(db, dose_id):
    return (await db.execute(select(m.DosePrevista).where(m.DosePrevista.id == dose_id)
                             .execution_options(populate_existing=True))).scalar_one()


def test_registro_sob_demanda_cria_dose_e_resumo(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        reg = await _post(client, SOB, x.headers, _dar(x.row, 60))
        assert (reg["origem"], reg["motivo_sob_demanda"], reg["divergencias"]) == ("sob_demanda", "Queixa de dor", None)
        assert reg["executor_id"] == x.user.id and reg["previsto_em"] == reg["ocorrido_em"]
        dose = await _dose(db, reg["dose_prevista_id"])
        assert (dose.origem, dose.situacao, dose.motivo_sob_demanda) == ("sob_demanda", "prevista", "Queixa de dor")
        acoes = set((await db.scalars(select(m.Auditoria.acao).where(
            m.Auditoria.registro_id.in_([reg["id"], dose.id])))).all())
        assert acoes == {"doses_previstas.prever", "administracoes.registrar"}
        # A dose do SOS não é pendente na lista de doses.
        doses = (await client.get(DOSE, headers=x.headers, params={"prescricao_id": x.row["id"]})).json()
        assert [(d["origem"], d["pendente"], d["motivo_sob_demanda"]) for d in doses] == [
            ("sob_demanda", False, "Queixa de dor")]
        lista = (await client.get(ADM, headers=x.headers, params={"prescricao_id": x.row["id"]})).json()
        assert [(a["origem"], a["motivo_sob_demanda"]) for a in lista] == [("sob_demanda", "Queixa de dor")]
        resumo = (await client.get(PRE + x.row["id"], headers=x.headers)).json()["sos_resumo"]
        dada = datetime.fromisoformat(reg["ocorrido_em"])
        assert datetime.fromisoformat(resumo["ultima_administrada_em"]) == dada
        assert datetime.fromisoformat(resumo["pode_a_partir_de"]) == dada + timedelta(minutes=360)
        assert (resumo["ultimo_resultado"], resumo["administradas_24h"]) == ("administrada", 1)
        # Prescrição de horário fixo não tem resumo de SOS.
        fixa = await _post(client, PRE, x.headers, _prescription(x.resident, x.medicine))
        assert fixa["sos_resumo"] is None
    asyncio.run(h._with_client(c5_db, scenario))


def test_intervalo_minimo_pede_justificativa_e_grava(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        await _post(client, SOB, x.headers, _dar(x.row, 60))
        r = await client.post(SOB, headers=x.headers, json=_dar(x.row, 180))
        assert r.status_code == 409, r.text
        detalhe = r.json()["detail"]
        assert detalhe["code"] == "REGISTRO_DIVERGENTE"
        assert [d["chave"] for d in detalhe["divergencias"]] == ["intervalo_minimo"]
        assert "13:00" in detalhe["divergencias"][0]["texto"]
        # Nada foi gravado na recusa.
        assert len((await client.get(DOSE, headers=x.headers, params={"prescricao_id": x.row["id"]})).json()) == 1
        reg = await _post(client, SOB, x.headers, _dar(x.row, 180, justificativa_divergencia="Dor intensa, médico avisado"))
        assert (reg["divergencias"], reg["justificativa_divergencia"]) == (["intervalo_minimo"], "Dor intensa, médico avisado")
        # Fora do intervalo, sem divergência; a janela de horário não se aplica.
        reg = await _post(client, SOB, x.headers, _dar(x.row, 180 + 361))
        assert reg["divergencias"] is None
    asyncio.run(h._with_client(c5_db, scenario))


def test_intervalo_conta_dose_registrada_depois_no_retroativo(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        await _post(client, SOB, x.headers, _dar(x.row, 600))
        r = await client.post(SOB, headers=x.headers, json=_dar(x.row, 400))
        assert r.status_code == 409 and r.json()["detail"]["divergencias"][0]["chave"] == "intervalo_minimo"
    asyncio.run(h._with_client(c5_db, scenario))


def test_maximo_24h_pede_justificativa(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock, sos_intervalo_minimo_min=60, sos_max_doses_24h=2)
        await _post(client, SOB, x.headers, _dar(x.row, 60))
        await _post(client, SOB, x.headers, _dar(x.row, 180))
        r = await client.post(SOB, headers=x.headers, json=_dar(x.row, 300))
        assert r.status_code == 409, r.text
        assert [d["chave"] for d in r.json()["detail"]["divergencias"]] == ["maximo_24h"]
        reg = await _post(client, SOB, x.headers, _dar(x.row, 300, justificativa_divergencia="Conduta do médico"))
        assert reg["divergencias"] == ["maximo_24h"]
        # Recusa não conta como dose dada nem pede justificativa de intervalo.
        reg = await _post(client, SOB, x.headers, _dar(x.row, 310, resultado="recusada", quantidade_realizada=None,
                                                         justificativa="Recusou"))
        assert reg["divergencias"] is None
        resumo = (await client.get(PRE + x.row["id"], headers=x.headers)).json()["sos_resumo"]
        assert (resumo["ultimo_resultado"], resumo["administradas_24h"]) == ("recusada", 3)
    asyncio.run(h._with_client(c5_db, scenario))


def test_quantidade_diferente_pede_justificativa(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        r = await client.post(SOB, headers=x.headers, json=_dar(x.row, 60, quantidade_realizada="2"))
        assert r.status_code == 409 and [d["chave"] for d in r.json()["detail"]["divergencias"]] == ["quantidade"]
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize("campos", [
    {"resultado": "omitida", "quantidade_realizada": None, "justificativa": "Não feito"},
    {"motivo": "   "},
    {"motivo": None},
    {"ocorrido_em": None},
    {"resultado": "recusada", "quantidade_realizada": None},
    {"prn": True},
])
def test_payload_invalido(c5_db, clock, campos):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        corpo = {k: v for k, v in {**_dar(x.row, 60), **campos}.items() if v is not None or k == "quantidade_realizada"}
        if campos.get("motivo", "") is None:
            corpo.pop("motivo", None)
        if "ocorrido_em" in campos:
            corpo.pop("ocorrido_em", None)
        r = await client.post(SOB, headers=x.headers, json=corpo)
        assert r.status_code == 422, r.text
        assert (await db.scalar(select(m.DosePrevista.id).where(m.DosePrevista.prescricao_id == x.row["id"]))) is None
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize(("minutos", "status"), [(60 * 24 + 5, 422), (-5, 422)])
def test_futuro_e_antes_da_ativacao(c5_db, clock, minutos, status):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        r = await client.post(SOB, headers=x.headers, json=_dar(x.row, minutos))
        assert r.status_code == status, r.text
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize("caso", ["horario_fixo", "rascunho", "suspensa", "encerrada"])
def test_prescricao_que_nao_aceita_sob_demanda(c5_db, clock, caso):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        alvo = x.row
        if caso == "horario_fixo":
            outro = await _post(client, MED, x.headers, {"nome": "Losartana", "unidade": "comprimido"})
            alvo = await _post(client, PRE, x.headers, _prescription(x.resident, outro))
            alvo = await _post(client, PRE + alvo["id"] + "/ativar", x.headers, {
                **_schedule(), "vigencia_inicio": (NOW + timedelta(hours=1)).isoformat()}, 200)
        elif caso == "rascunho":
            alvo = await _post(client, PRE, x.headers, _prescription(x.resident, x.medicine, **SOS))
        else:
            await _post(client, PRE + x.row["id"] + ("/suspender" if caso == "suspensa" else "/encerrar"),
                        x.headers, {"motivo": "Teste"}, 200)
        r = await client.post(SOB, headers=x.headers, json=_dar(alvo, 60 * 24 - 1))
        assert r.status_code == 409, r.text
    asyncio.run(h._with_client(c5_db, scenario))


def test_sem_permissao_403_e_outra_ilpi_404(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        sem = await h._create_ilpi_user(db, x.ilpi, permissions=KEYS - {"administracoes:criar"},
                                        profile_key="sem_administrar", nome="Sem administrar")
        await db.commit()
        r = await client.post(SOB, headers=h._auth_headers(sem, scope="ilpi", ilpi_id=x.ilpi.id), json=_dar(x.row, 60))
        assert r.status_code == 403, r.text
        _, _, _, outra = await _setup(db)
        r = await client.post(SOB, headers=outra, json=_dar(x.row, 60))
        assert r.status_code == 404, r.text
        assert (await db.scalar(select(m.DosePrevista.id).where(m.DosePrevista.prescricao_id == x.row["id"]))) is None
    asyncio.run(h._with_client(c5_db, scenario))


def test_estorno_sem_substituto_cancela_com_substituto_mantem(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        a = await _post(client, SOB, x.headers, _dar(x.row, 60))
        b = await _post(client, SOB, x.headers, _dar(x.row, 60 * 8))
        # Com substituto: a dose fica, o substituto não recalcula divergência.
        sub = await _post(client, ADM + a["id"] + "/estornar", x.headers, {
            "motivo": "Quantidade errada", "substituto": {
                "resultado": "administrada", "ocorrido_em": _em(60), "quantidade_realizada": "2"}}, 200)
        assert sub["substituto"]["dose_prevista_id"] == a["dose_prevista_id"]
        assert (await _dose(db, a["dose_prevista_id"])).situacao == "prevista"
        r = await client.post(ADM + b["id"] + "/estornar", headers=x.headers, json={
            "motivo": "x", "substituto": {"resultado": "omitida", "ocorrido_em": _em(60 * 8), "justificativa": "x"}})
        assert r.status_code == 422, r.text
        # Sem substituto: a dose é cancelada com o motivo e não volta a ser pendente.
        await _post(client, ADM + b["id"] + "/estornar", x.headers, {"motivo": "Registrado no residente errado"}, 200)
        dose = await _dose(db, b["dose_prevista_id"])
        assert (dose.situacao, dose.motivo_cancelamento, dose.cancelado_por) == (
            "cancelada", "Registrado no residente errado", x.user.id)
        pendentes = (await client.get(DOSE, headers=x.headers, params={"pendentes": True})).json()
        assert pendentes == []
        # A dose cancelada não é reaberta pelo registro comum de dose.
        r = await client.post(ADM, headers=x.headers, json={
            "dose_prevista_id": b["dose_prevista_id"], "resultado": "administrada",
            "ocorrido_em": _em(60 * 8), "quantidade_realizada": "1"})
        assert r.status_code == 409, r.text
        resumo = (await client.get(PRE + x.row["id"], headers=x.headers)).json()["sos_resumo"]
        assert resumo["administradas_24h"] == 1
    asyncio.run(h._with_client(c5_db, scenario))


def test_intervalo_conta_a_versao_substituida(c5_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        await _post(client, SOB, x.headers, _dar(x.row, 60 * 23))
        nova = await _post(client, PRE + x.row["id"] + "/substituir", x.headers, {
            "motivo": "Muda a dose", "prescricao": _prescription(x.resident, x.medicine, **SOS),
            "programacao": {**_ativacao(), "vigencia_inicio": clock[0].isoformat()}})
        clock[0] = NOW + timedelta(days=1, hours=1)
        r = await client.post(SOB, headers=x.headers, json=_dar(nova, 60 * 24 + 30))
        assert r.status_code == 409, r.text
        assert [d["chave"] for d in r.json()["detail"]["divergencias"]] == ["intervalo_minimo"]
    asyncio.run(h._with_client(c5_db, scenario))


async def _orfa_e_controle(client, db, clock):
    """Uma dose sob demanda sem registro vigente (estado só alcançável forçando o banco)
    e, como controle, uma dose programada atrasada sem registro."""
    x = await _sos(client, db, clock)
    reg = await _post(client, SOB, x.headers, _dar(x.row, 60 * 23))
    await db.execute(update(m.Administracao).where(m.Administracao.id == reg["id"]).values(
        estornado_em=clock[0], estornado_por=x.user.id, motivo_estorno="Forçado no teste"))
    await db.commit()
    outro = await _post(client, MED, x.headers, {"nome": "Losartana", "unidade": "comprimido"})
    fixa = await _post(client, PRE, x.headers, _prescription(x.resident, outro))
    await _post(client, PRE + fixa["id"] + "/ativar", x.headers, {
        **_schedule(horarios=["12:30"]), "vigencia_inicio": clock[0].isoformat()}, 200)
    clock[0] = NOW + timedelta(days=1, hours=1)
    programada = (await db.scalars(select(m.DosePrevista).where(m.DosePrevista.prescricao_id == fixa["id"])
                                   .order_by(m.DosePrevista.previsto_em))).first()
    await db.commit()
    return x, reg["dose_prevista_id"], programada.id


def test_consumidores_ignoram_dose_sob_demanda(c5_db, clock):
    async def scenario(client, db):
        x, orfa, programada = await _orfa_e_controle(client, db, clock)
        agora = clock[0]
        # Central de Alertas: só a programada fica "sem registro".
        c = alertas._Coletor({}, {})
        await alertas._plantao(db, x.ilpi.id, agora, c, doses=True)
        doses = [i for i in c.itens if i["regra"] == "doses_sem_registro"]
        assert len(doses) == 1 and doses[0]["titulo"].startswith("1 dose")
        # Passagem: a dose sob demanda não é "aberto".
        itens = [{"origem": "atividade", "regra": "medicacao", "referencia_id": ref} for ref in (orfa, programada)]
        await passagem._situacao_atual(db, SimpleNamespace(ilpi_id=x.ilpi.id, user=x.user), itens)
        assert [i["situacao_atual"] for i in itens] == ["resolvido", "aberto"]
        # Plantão (agenda / Meu Plantão): só a programada é item a fazer.
        plantao = await h._create_ilpi_user(db, x.ilpi, permissions=KEYS | {"plantao:ler"},
                                            profile_key="c5_plantao", nome="Plantao")
        await db.commit()
        r = await client.get("/api/plantao/", headers=h._auth_headers(plantao, scope="ilpi", ilpi_id=x.ilpi.id),
                             params={"a_partir_de": (agora - timedelta(hours=3)).isoformat(),
                                     "ate": (agora + timedelta(hours=1)).isoformat()})
        assert r.status_code == 200, r.text
        assert [i["registro_id"] for i in r.json() if i["origem"] == "medicacao"] == [programada]
    asyncio.run(h._with_client(c5_db, scenario))


# ---- Portal da família (D12): o SOS fica fora do percentual ----

@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def portal_db(request, tmp_path):
    from .test_d3_admissao_migration import _ref, _url as _url_d3
    ref = _ref(SimpleNamespace(param=request.param), tmp_path)
    migrar_de_modelo(_url_d3(ref), "head")
    return ref


def test_portal_nao_conta_sos(portal_db):
    from .test_303_portal_categorias import TODAS, _familiar_liberado
    from .test_d3_admissao import _client

    async def op(client, db):
        c, _, hf = await _familiar_liberado(client, db)
        assert (await client.put("/api/portal/config", headers=c.ha, json={"ativo": True, "categorias": TODAS})).status_code == 200
        agora = datetime.now(timezone.utc)
        med = m.Medicamento(ilpi_id=c.a.id, nome="Paracetamol")
        db.add(med)
        await db.flush()
        pre = m.Prescricao(residente_id=c.ra, ilpi_id=c.a.id, medicamento_id=med.id, prescritor="Dra", dose="1",
                           inicio=date.today() - timedelta(days=2), **SOS)
        db.add(pre)
        await db.flush()
        # #446: a programação grava o fuso da ILPI (trava em tempo.py), como a ativação faz.
        prog = m.ProgramacaoMedicacao(ilpi_id=c.a.id, residente_id=c.ra, prescricao_id=pre.id, horarios=[],
                                      timezone=zona(c.a.fuso_horario).key, vigencia_inicio=agora - timedelta(days=2),
                                      autor_id=c.adm.id)
        db.add(prog)
        await db.flush()
        programada = m.DosePrevista(ilpi_id=c.a.id, residente_id=c.ra, prescricao_id=pre.id, programacao_id=prog.id,
                                    previsto_em=agora - timedelta(hours=3))
        sob = m.DosePrevista(ilpi_id=c.a.id, residente_id=c.ra, prescricao_id=pre.id, programacao_id=prog.id,
                             previsto_em=agora - timedelta(hours=1), origem="sob_demanda", motivo_sob_demanda="Dor")
        db.add_all([programada, sob])
        await db.flush()
        db.add(m.Administracao(ilpi_id=c.a.id, residente_id=c.ra, prescricao_id=pre.id, dose_prevista_id=sob.id,
                               resultado="administrada", ocorrido_em=sob.previsto_em, executor_id=c.adm.id,
                               registrado_em=agora, quantidade_realizada=1))
        await db.commit()
        corpo = (await client.get("/api/portal/resumo", headers=hf)).json()
        assert corpo["medicacao"] == {"feitos": 0, "total": 1, "percentual": 0}
    asyncio.run(_client(portal_db, op))


def test_concorrencia_registro_espera_a_trava(c5_db, clock):
    """Dois registros da mesma prescrição passam um de cada vez (lock da prescrição):
    o segundo vê o primeiro e cai no intervalo mínimo. Só o PostgreSQL tem escrita
    concorrente de verdade."""
    if "postgresql" not in str(_url(c5_db)):
        pytest.skip("concorrencia real so no PostgreSQL")

    async def scenario(client, db):
        x = await _sos(client, db, clock)
        await db.execute(update(m.Prescricao).where(m.Prescricao.id == x.row["id"])
                         .values(lock_version=m.Prescricao.lock_version + 1))
        tarefa = asyncio.create_task(client.post(SOB, headers=x.headers, json=_dar(x.row, 60)))
        await asyncio.sleep(1.5)
        assert not tarefa.done(), "o registro deveria esperar a trava da prescricao"
        await db.rollback()
        assert (await tarefa).status_code == 201
        r = await client.post(SOB, headers=x.headers, json=_dar(x.row, 70))
        assert r.status_code == 409 and r.json()["detail"]["divergencias"][0]["chave"] == "intervalo_minimo"
    asyncio.run(h._with_client(c5_db, scenario))


# ---- Migration 063 ----

def test_063_sobe_desce_e_sobe(c5_migration_db):
    _migrate(c5_migration_db, "upgrade", "063_motivo_sob_demanda")
    _migrate(c5_migration_db, "downgrade", "062_posologia_sos")
    _migrate(c5_migration_db, "upgrade", "063_motivo_sob_demanda")


def test_063_banco_exige_motivo_so_no_sob_demanda(c5_db, clock):
    async def scenario(client, db):
        from sqlalchemy.exc import IntegrityError
        x = await _sos(client, db, clock)
        reg = await _post(client, SOB, x.headers, _dar(x.row, 60))
        for valores in ({"motivo_sob_demanda": None}, {"motivo_sob_demanda": "  "}, {"origem": "programada"}):
            with pytest.raises(IntegrityError):
                await db.execute(update(m.DosePrevista).where(m.DosePrevista.id == reg["dose_prevista_id"]).values(**valores))
                await db.commit()
            await db.rollback()
    asyncio.run(h._with_client(c5_db, scenario))


def test_063_downgrade_recusa_com_motivo(c5_head_db, clock):
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        await _post(client, SOB, x.headers, _dar(x.row, 60))
    asyncio.run(h._with_client(c5_head_db, scenario))
    resultado = _migrate(c5_head_db, "downgrade", "062_posologia_sos", success=False)
    assert "063 recusa downgrade" in resultado.stdout + resultado.stderr


def test_437_lista_so_sos_ativo_da_ilpi(c5_db, clock):
    """#437: o Meu Plantão pede `situacao=ativa&tipo_posologia=se_necessario`; outra ILPI não aparece."""
    async def scenario(client, db):
        x = await _sos(client, db, clock)
        outro = await _post(client, MED, x.headers, {"nome": "Losartana", "unidade": "comprimido"})
        fixa = await _post(client, PRE, x.headers, _prescription(x.resident, outro))
        rascunho_sos = await _post(client, PRE, x.headers, _prescription(x.resident, outro, **SOS))
        _, _, other_resident, outra = await _setup(db)
        med_outra = await _post(client, MED, outra, {"nome": "Dipirona", "unidade": "comprimido"})
        sos_outra = await _post(client, PRE, outra, _prescription(other_resident, med_outra, **SOS))
        await _post(client, PRE + sos_outra["id"] + "/ativar", outra, _ativacao(), 200)

        r = await client.get(PRE, headers=x.headers, params={"situacao": "ativa", "tipo_posologia": "se_necessario"})
        assert r.status_code == 200, r.text
        assert [p["id"] for p in r.json()] == [x.row["id"]]
        assert r.json()[0]["sos_resumo"]["administradas_24h"] == 0
        todos = {p["id"] for p in (await client.get(PRE, headers=x.headers)).json()}
        assert {x.row["id"], fixa["id"], rascunho_sos["id"]} <= todos and sos_outra["id"] not in todos
        r = await client.get(PRE, headers=x.headers, params={"tipo_posologia": "outro"})
        assert r.status_code == 422, r.text
    asyncio.run(h._with_client(c5_db, scenario))
