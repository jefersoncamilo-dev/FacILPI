"""Pós-QA E1.1/E1.2 (#371): horário fixo é hora local da ILPI.

O fuso do navegador (enviado em ``timezone``) não decide a hora clínica: a
ativação e a programação usam o fuso da ILPI. Com o relógio congelado na
madrugada de Brasília (00:00–03:00, quando UTC já está no dia seguinte), os
horários de hoje ainda não passados são gerados para hoje.
"""
import asyncio
import time as _time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from src.application import tempo

from . import test_c5_medicacao as c5
from . import test_d2_rotina as d2
from .test_c5_medicacao import DOSE, MED, PRE, _post, _prescription, c5_db, clock  # noqa: F401
from .test_c5_medicacao_migration import c5_migration_db  # noqa: F401
from .test_d2_rotina import rotina_db  # noqa: F401

SP = ZoneInfo("America/Sao_Paulo")


def _brt(h, mi):
    return datetime(2026, 9, 8, h, mi, tzinfo=SP).astimezone(timezone.utc)


async def _setup_sp(db):
    """ILPI sem fuso configurado: vale o padrão (P1) America/Sao_Paulo."""
    h = c5.h
    ilpi = h._new_institution("ILPI 371")
    user = await h._create_ilpi_user(db, ilpi, permissions=c5.KEYS, profile_key="c5_explicit", nome="Digitador 371")
    resident = await h._create_residente(db, ilpi.id)
    await db.commit()
    return resident, h._auth_headers(user, scope="ilpi", ilpi_id=ilpi.id)


async def _ativar(client, db, clock, agora, horarios):
    clock[0] = agora
    resident, headers = await _setup_sp(db)
    medicine = await _post(client, MED, headers, {"nome": "Paracetamol 371", "unidade": "comprimido"})
    row = await _post(client, PRE, headers, _prescription(resident, medicine))
    # Navegador em Etc/UTC: o valor é ignorado pelo backend.
    payload = {"horarios": horarios, "timezone": "Etc/UTC", "vigencia_inicio": agora.isoformat()}
    row = await _post(client, PRE + row["id"] + "/ativar", headers, payload, 200)
    doses = (await client.get(DOSE, headers=headers, params={"prescricao_id": row["id"]})).json()
    return row, sorted(datetime.fromisoformat(d["previsto_em"].replace("Z", "+00:00")) for d in doses)


@pytest.mark.parametrize("hora,minuto", [(0, 30), (1, 48), (2, 59)])
def test_madrugada_gera_item_das_03h_de_hoje(c5_db, clock, hora, minuto):
    async def scenario(client, db):
        row, doses = await _ativar(client, db, clock, _brt(hora, minuto), ["03:00"])
        assert row["programacao"]["timezone"] == "America/Sao_Paulo"
        assert doses[0] == _brt(3, 0)
        assert all(d.astimezone(SP).strftime("%H:%M") == "03:00" for d in doses)
    asyncio.run(c5.h._with_client(c5_db, scenario))


def test_ativacao_01h13_gera_as_quatro_doses_de_hoje(c5_db, clock):
    async def scenario(client, db):
        _, doses = await _ativar(client, db, clock, _brt(1, 13), ["04:00", "06:00", "14:00", "22:00"])
        hoje = [d for d in doses if d.astimezone(SP).date() == _brt(1, 13).astimezone(SP).date()]
        assert hoje == [_brt(4, 0), _brt(6, 0), _brt(14, 0), _brt(22, 0)]
    asyncio.run(c5.h._with_client(c5_db, scenario))


def test_programacao_de_cuidado_grava_fuso_da_ilpi(rotina_db):
    async def op(client, db):
        ilpi = d2._new_institution()
        user = await d2._create_ilpi_user(db, ilpi, permissions=d2.PAIS6 | d2.D2_ALL)
        rev = await d2._create_funcionario(db, ilpi)
        res = await d2._create_residente(db, ilpi.id)
        await db.commit()
        h = d2._headers(user, ilpi_id=ilpi.id)
        pid, iid = await d2._setup_pais_vigente(client, h, res.id, rev.id, db=db)
        payload = d2._prog_payload(pid, iid) | {"timezone": "Etc/UTC"}
        r = await client.post("/api/programacoes-cuidado/", json=payload, headers=h)
        assert r.status_code == 201, r.text
        assert r.json()["timezone"] == "America/Sao_Paulo"
        ocorrencias = (await client.get("/api/ocorrencias-cuidado/", params={"programacao_id": r.json()["id"]},
                                        headers=h)).json()
        horas = {datetime.fromisoformat(o["previsto_em"].replace("Z", "+00:00")).astimezone(SP).strftime("%H:%M")
                 for o in ocorrencias}
        assert horas == {"08:00", "20:00"}
        # Sem timezone no payload também funciona (campo opcional e ignorado).
        payload.pop("timezone")
        assert (await client.post("/api/programacoes-cuidado/", json=payload, headers=h)).status_code in (201, 409)
    asyncio.run(d2._with_client(rotina_db, op))


def test_fuso_independe_do_fuso_do_processo(monkeypatch):
    """A conversão usa o fuso da ILPI mesmo com o processo em outro TZ."""
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    if hasattr(_time, "tzset"):
        _time.tzset()
    try:
        assert tempo.zona(None).key == "America/Sao_Paulo"
        assert tempo.agora_local(tempo.zona(None), _brt(1, 48)).strftime("%H:%M") == "01:48"
    finally:
        monkeypatch.delenv("TZ", raising=False)
        if hasattr(_time, "tzset"):
            _time.tzset()


def test_zona_padrao_e_invalida():
    assert tempo.zona("").key == tempo.FUSO_PADRAO
    assert tempo.zona("America/Manaus").key == "America/Manaus"
    assert tempo.zona("Nao/Existe").key == tempo.FUSO_PADRAO
