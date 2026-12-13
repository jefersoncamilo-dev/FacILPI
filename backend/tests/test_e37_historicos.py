"""E3.7 (D56, D53): a linha do tempo diz o cuidado ou o remédio, o resultado,
o consumo, o motivo e o horário previsto (quem fez vem em autor_nome)."""
import asyncio
import re
from datetime import datetime, timezone

from .test_d4_prontuario import (
    ALL_CLINICAL, _create_ilpi_user, _create_residente, _headers, _new_id, _new_inst, _pront_url,
    _seed_administracao, _seed_execucao, _seed_medicacao_prescricao, _with_client, prontuario_db,  # noqa: F401
)
from src.infrastructure import models as m

PREVISTO = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em Brasília


def test_linha_do_tempo_diz_o_que_resultado_consumo_motivo_e_horario(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        db.add(ilpi)
        await db.flush()
        user = await _create_ilpi_user(db, ilpi, permissions=ALL_CLINICAL)
        res = await _create_residente(db, ilpi.id)
        execu = await _seed_execucao(db, ilpi.id, res.id, user.id, when=PREVISTO)
        execu.percentual_consumido = 50
        oc = await db.get(m.OcorrenciaCuidado, execu.ocorrencia_id)
        (await db.get(m.PaisIntervencao, oc.intervencao_id)).descricao = "Almoço"
        recusa = await _seed_execucao(db, ilpi.id, res.id, user.id, when=PREVISTO)
        recusa.resultado, recusa.justificativa = "recusada", "Sem fome"
        _, presc = await _seed_medicacao_prescricao(db, ilpi.id, res.id, user.id)
        presc.medicamento_snapshot = {"nome": "Dipirona", "concentracao": "500 mg"}
        presc.unidade = "cp"
        await _seed_administracao(db, ilpi.id, res.id, presc.id, _new_id(), user.id, when=PREVISTO)
        await db.commit()

        r = await client.get(_pront_url(res.id), headers=_headers(user, ilpi_id=ilpi.id))
        assert r.status_code == 200, r.text
        resumos = {e["resumo"] for e in r.json()["items"]}
        assert "Almoço: feito, 50%, previsto às 12:00" in resumos, resumos
        assert "Interv exec dummy: recusado, motivo: Sem fome, previsto às 12:00" in resumos, resumos
        assert "Dipirona 500 mg (1 cp): administrada, dose das 12:00" in resumos, resumos
        # Sem o texto antigo, sem acento faltando, sem código.
        for resumo in resumos:
            assert not re.search(r"Execucao|Administracao|Intercorrencia|Avaliacao|Ocupacao|Ausencia|Saida", resumo), resumo
    asyncio.run(_with_client(prontuario_db, op))
