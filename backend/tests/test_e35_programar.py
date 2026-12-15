"""E3.5: a mesma intervenção não recebe o mesmo horário duas vezes em vigências
que se sobrepõem; outro horário, ou depois de encerrar, continua permitido."""
import asyncio
from datetime import datetime, timedelta, timezone

from .test_d2_rotina import (
    D2_ALL, PAIS6, _code, _create_funcionario, _create_ilpi_user, _create_residente, _headers,
    _headers_aprovador, _new_institution, _prog_payload, _setup_pais_vigente, _with_client, rotina_db,  # noqa: F401
)

URL = "/api/programacoes-cuidado/"


def test_mesmo_horario_na_mesma_intervencao_e_recusado(rotina_db):
    async def op(client, db):
        ilpi = _new_institution()
        user = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | D2_ALL)
        rev = await _create_funcionario(db, ilpi)
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h = _headers(user, ilpi_id=ilpi.id)
        pid, iid = await _setup_pais_vigente(client, h, res.id, rev.id,
                                             headers_aprovador=await _headers_aprovador(db, ilpi.id, user))
        primeira = await client.post(URL, json=_prog_payload(pid, iid), headers=h)
        assert primeira.status_code == 201, primeira.text

        repetida = await client.post(URL, json=_prog_payload(pid, iid) | {"horarios": ["12:00", "20:00"]}, headers=h)
        assert repetida.status_code == 409 and _code(repetida) == "HORARIO_JA_PROGRAMADO", repetida.text
        assert "20:00" in repetida.json()["detail"]["message"] and "08:00" not in repetida.json()["detail"]["message"]

        outro = await client.post(URL, json=_prog_payload(pid, iid) | {"horarios": ["12:00"]}, headers=h)
        assert outro.status_code == 201, outro.text

        # Vigência que só começa depois do fim de uma programação com fim: sem sobreposição.
        fim = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        com_fim = await client.post(URL, json=_prog_payload(pid, iid) | {"horarios": ["15:00"], "vigencia_fim": fim}, headers=h)
        assert com_fim.status_code == 201, com_fim.text
        depois = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        seguinte = await client.post(URL, json=_prog_payload(pid, iid) | {"horarios": ["15:00"], "vigencia_inicio": depois}, headers=h)
        assert seguinte.status_code == 201, seguinte.text
    asyncio.run(_with_client(rotina_db, op))
