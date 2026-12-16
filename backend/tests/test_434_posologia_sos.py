"""#434 (Fase B, M1): posologia "a cada X horas" e "se necessário" (SOS) na prescrição.

Aceite (D9 e D11):
- "a cada X horas" aceita só divisores de 24 e vira horários fixos na ativação,
  a partir do primeiro horário; materialização e janela seguem as do horário fixo;
- "se necessário" exige indicação, intervalo mínimo e máximo em 24 horas, e não
  gera dose prevista nem é renovado pelo horizonte do plantão;
- a checagem de duplicidade (043) vale para o SOS;
- texto livre "SOS" na frequência de horário fixo continua recusado;
- o banco recusa parâmetro fora do tipo, e o downgrade recusa se houver SOS.
"""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from src.application import medicacao
from . import test_fase5a3b_sinais_vitais_rbac_tenant as h
from .test_c5_medicacao import (DOSE, MED, NOW, PRE, _post, _prescription, _schedule, _setup,  # noqa: F401
                                c5_db, c5_head_db, clock)
from .test_c5_medicacao_migration import _migrate, c5_migration_db  # noqa: F401

SOS = {"tipo_posologia": "se_necessario", "sos_indicacao": "Dor", "sos_intervalo_minimo_min": 360,
       "sos_max_doses_24h": 4}


def _ativacao(**fields):
    """Ativação sem horários fixos: o tipo da prescrição decide o que é pedido."""
    corpo = _schedule()
    corpo.pop("horarios")
    return {**corpo, **fields}


async def _rascunho(client, db, **prescricao):
    ilpi, user, resident, headers = await _setup(db)
    medicine = await _post(client, MED, headers, {"nome": "Dipirona", "unidade": "comprimido"})
    row = await _post(client, PRE, headers, _prescription(resident, medicine, **prescricao))
    return ilpi, user, resident, headers, medicine, row


async def _contagem(db, model):
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


@pytest.mark.parametrize(("intervalo", "primeiro", "esperados"), [
    (8, "06:00", ["06:00", "14:00", "22:00"]),
    (6, "09:30", ["03:30", "09:30", "15:30", "21:30"]),
    (12, "20:00", ["08:00", "20:00"]),
    (24, "07:00", ["07:00"]),
])
def test_intervalo_vira_horarios_fixos(c5_db, clock, intervalo, primeiro, esperados):
    async def scenario(client, db):
        _, _, _, headers, _, row = await _rascunho(client, db, tipo_posologia="intervalo", intervalo_horas=intervalo)
        assert (row["tipo_posologia"], row["intervalo_horas"], row["frequencia"]) == (
            "intervalo", intervalo, f"a cada {intervalo} h")
        ativa = await _post(client, PRE + row["id"] + "/ativar", headers, _ativacao(primeiro_horario=primeiro), 200)
        assert ativa["programacao"]["horarios"] == esperados
        doses = (await client.get(DOSE, headers=headers, params={"prescricao_id": row["id"], "limit": 500})).json()
        # Janela de 7 dias a partir de NOW (12:00 UTC, fuso da ILPI em UTC): exatamente os horários gerados.
        assert {d["previsto_em"][11:16] for d in doses} == set(esperados)
        assert len(doses) == 7 * len(esperados)
        assert all(d["origem"] == "programada" for d in doses)
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize("campos", [
    {"tipo_posologia": "intervalo", "intervalo_horas": 5},
    {"tipo_posologia": "intervalo", "intervalo_horas": 36},
    {"tipo_posologia": "intervalo"},
    {"intervalo_horas": 8},
    {"tipo_posologia": "intervalo", "intervalo_horas": 8, "frequencia": "3x ao dia"},
    {**SOS, "sos_indicacao": None},
    {**SOS, "sos_indicacao": "  "},
    {**SOS, "sos_intervalo_minimo_min": None},
    {**SOS, "sos_intervalo_minimo_min": 0},
    {**SOS, "sos_max_doses_24h": None},
    {**SOS, "sos_max_doses_24h": 0},
    {**SOS, "intervalo_horas": 8},
    {**SOS, "frequencia": "se necessario"},
    {"sos_indicacao": "Dor"},
    {"tipo_posologia": "semanal"},
])
def test_posologia_incoerente_recusada(c5_db, clock, campos):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db)
        medicine = await _post(client, MED, headers, {"nome": "Dipirona"})
        r = await client.post(PRE, headers=headers, json=_prescription(resident, medicine, **campos))
        assert r.status_code == 422, r.text
        assert await _contagem(db, h.m.Prescricao) == 0
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize(("prescricao", "ativacao"), [
    ({"tipo_posologia": "intervalo", "intervalo_horas": 8}, {"horarios": ["06:00", "14:00", "22:00"]}),
    ({"tipo_posologia": "intervalo", "intervalo_horas": 8}, {}),
    ({}, {"primeiro_horario": "06:00"}),
    ({}, {}),
    ({}, {"horarios": ["06:00"], "primeiro_horario": "06:00"}),
    (SOS, {"horarios": ["06:00"]}),
    (SOS, {"primeiro_horario": "06:00"}),
])
def test_ativacao_por_tipo_e_atomica(c5_db, clock, prescricao, ativacao):
    async def scenario(client, db):
        _, _, _, headers, _, row = await _rascunho(client, db, **prescricao)
        r = await client.post(PRE + row["id"] + "/ativar", headers=headers, json=_ativacao(**ativacao))
        assert r.status_code == 422, r.text
        assert (await client.get(PRE + row["id"], headers=headers)).json() == row
        for model in (h.m.ProgramacaoMedicacao, h.m.DosePrevista):
            assert await _contagem(db, model) == 0
    asyncio.run(h._with_client(c5_db, scenario))


def test_sos_sem_horario_sem_dose_e_fora_do_horizonte(c5_db, clock):
    async def scenario(client, db):
        ilpi, user, _, headers, _, row = await _rascunho(client, db, **SOS)
        assert row["frequencia"] == "se necessário"
        assert (row["sos_indicacao"], row["sos_intervalo_minimo_min"], row["sos_max_doses_24h"]) == ("Dor", 360, 4)
        ativa = await _post(client, PRE + row["id"] + "/ativar", headers, _ativacao(), 200)
        assert ativa["situacao"] == "ativa" and ativa["programacao"]["horarios"] == []
        assert ativa["programacao"]["cobertura_ate"] is None
        assert await _contagem(db, h.m.DosePrevista) == 0
        # O SOS não tem dose programada para reconciliar.
        r = await client.post(PRE + row["id"] + "/reconciliar", headers=headers)
        assert r.status_code == 409, r.text
        # A leitura do plantão não renova o SOS nem grava auditoria vazia.
        auditoria = await _contagem(db, h.m.Auditoria)
        contexto = SimpleNamespace(ilpi_id=ilpi.id, user=SimpleNamespace(id=user.id))
        assert await medicacao.garantir_horizonte_doses(db, contexto, None, timedelta(days=2)) is False
        await db.commit()
        assert await _contagem(db, h.m.Auditoria) == auditoria
        assert await _contagem(db, h.m.DosePrevista) == 0
    asyncio.run(h._with_client(c5_db, scenario))


def test_duplicidade_043_vale_para_o_sos(c5_db, clock):
    async def scenario(client, db):
        _, _, resident, headers, medicine, fixa = await _rascunho(client, db)
        await _post(client, PRE + fixa["id"] + "/ativar", headers, _schedule(), 200)
        sos = await _post(client, PRE, headers, _prescription(resident, medicine, **SOS))
        assert [a["chave"] for a in sos["alertas"]] == [f"duplicidade:{fixa['id']}"]
        r = await client.post(PRE + sos["id"] + "/ativar", headers=headers, json=_ativacao())
        assert r.status_code == 409, r.text
        assert [a["chave"] for a in r.json()["detail"]["alertas"]] == [f"duplicidade:{fixa['id']}"]
    asyncio.run(h._with_client(c5_db, scenario))


def test_substituir_horario_fixo_por_sos(c5_db, clock):
    async def scenario(client, db):
        _, _, resident, headers, medicine, row = await _rascunho(client, db)
        await _post(client, PRE + row["id"] + "/ativar", headers, _schedule(), 200)
        nova = await _post(client, PRE + row["id"] + "/substituir", headers, {
            "motivo": "Passa a se necessário",
            "prescricao": _prescription(resident, medicine, **SOS),
            "programacao": _ativacao(confirmacoes=[], justificativa_alerta=None),
        })
        assert (nova["tipo_posologia"], nova["anterior_id"], nova["programacao"]["horarios"]) == (
            "se_necessario", row["id"], [])
        antiga = (await client.get(PRE + row["id"], headers=headers)).json()
        assert antiga["situacao"] == "substituida" and antiga["tipo_posologia"] == "horarios_fixos"
        doses = (await client.get(DOSE, headers=headers, params={"prescricao_id": row["id"]})).json()
        assert doses and all(d["situacao"] == "cancelada" for d in doses)
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize("violacao", ["sos_sem_parametros", "intervalo_fora", "intervalo_em_fixo", "origem"])
def test_banco_recusa_posologia_fora_do_tipo(c5_db, clock, violacao):
    async def scenario(client, db):
        _, _, _, headers, _, row = await _rascunho(client, db)
        await _post(client, PRE + row["id"] + "/ativar", headers, _schedule(), 200)
        P, D = h.m.Prescricao, h.m.DosePrevista
        comando = {
            "sos_sem_parametros": update(P).where(P.id == row["id"]).values(tipo_posologia="se_necessario"),
            "intervalo_fora": update(P).where(P.id == row["id"]).values(tipo_posologia="intervalo", intervalo_horas=5),
            "intervalo_em_fixo": update(P).where(P.id == row["id"]).values(intervalo_horas=8),
            "origem": update(D).where(D.prescricao_id == row["id"]).values(origem="avulsa"),
        }[violacao]
        with pytest.raises(IntegrityError):
            await db.execute(comando)
            await db.commit()
        await db.rollback()
    asyncio.run(h._with_client(c5_db, scenario))


def test_062_sobe_desce_e_sobe(c5_migration_db):
    _migrate(c5_migration_db, "upgrade", "062_posologia_sos")
    _migrate(c5_migration_db, "downgrade", "061_agenda_compromissos")
    _migrate(c5_migration_db, "upgrade", "062_posologia_sos")


def test_062_downgrade_recusa_com_sos(c5_head_db, clock):
    async def scenario(client, db):
        _, _, _, headers, _, row = await _rascunho(client, db, **SOS)
        await _post(client, PRE + row["id"] + "/ativar", headers, _ativacao(), 200)
    asyncio.run(h._with_client(c5_head_db, scenario))
    resultado = _migrate(c5_head_db, "downgrade", "061_agenda_compromissos", success=False)
    assert "062 recusa downgrade" in resultado.stdout + resultado.stderr
