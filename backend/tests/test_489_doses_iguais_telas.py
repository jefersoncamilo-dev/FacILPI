"""Revalidação R4 e R5 (#489): a mesma dose igual em todas as telas.

- Atrasados: `/plantao/` (Meu Plantão e aba Hoje) e a Central contam o mesmo.
- Dose anulada: a listagem diz quem anulou, e a auditoria guarda o motivo.
"""
import asyncio
import json
from datetime import datetime, timedelta

from sqlalchemy import select

from src.infrastructure import models as m

from . import test_c5_medicacao as c5
from .test_439_ficha_transferencia import (
    _agora, _cenario_pausa, _dose, _headers, _ocorrencia, _sem_registro, _with_client, prontuario_db,  # noqa: F401
)
from .test_c5_medicacao import ADM, NOW, _chain, _outcome, _post, c5_db, clock  # noqa: F401
from .test_c5_medicacao_migration import c5_migration_db  # noqa: F401


def test_atrasados_iguais_no_plantao_na_aba_hoje_e_na_central(prontuario_db):  # noqa: F811
    async def op(client, db):
        ilpi, enf, res, presc, prog = await _cenario_pausa(db)
        agora = _agora()
        atrasadas = {(await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(hours=h))).id for h in (2, 20)}
        await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(hours=25))  # fora da janela
        await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora + timedelta(hours=1))   # no prazo
        cuidado = await _ocorrencia(db, ilpi.id, res.id, enf.id, agora - timedelta(hours=2))
        await db.commit()
        h = _headers(enf, ilpi_id=ilpi.id)
        desde = (agora - timedelta(hours=24)).isoformat()

        async def fila(**filtro):
            itens = (await client.get("/api/plantao/", headers=h, params={"a_partir_de": desde, **filtro})).json()
            return {(i["origem"], i["registro_id"]) for i in itens
                    if i["residente_id"] == res.id and i["previsto_em"] and datetime.fromisoformat(i["previsto_em"]) < agora}

        esperado = {("medicacao", d) for d in atrasadas} | {("cuidado", cuidado.id)}
        assert await fila() == esperado                       # Meu Plantão
        assert await fila(residente_id=res.id) == esperado    # aba Hoje
        corpo = (await client.get("/api/central-alertas/", headers=h)).json()
        [doses] = _sem_registro(corpo, "doses_sem_registro", res.id)
        [cuidados] = _sem_registro(corpo, "cuidados_sem_registro", res.id)
        assert doses["titulo"].startswith("2 ") and cuidados["titulo"].startswith("1 ")
    asyncio.run(_with_client(prontuario_db, op))


def test_anulada_diz_quem_anulou_e_a_auditoria_guarda_o_motivo(c5_db, clock):  # noqa: F811
    async def scenario(client, db):
        ilpi, user, _, headers, _, _, doses = await _chain(client, db)
        clock[0] = NOW + timedelta(minutes=2)
        registro = await _post(client, ADM, headers, _outcome(doses[0]))
        revisor = await c5.h._create_ilpi_user(db, ilpi, permissions=c5.KEYS, profile_key="revisor_489")
        revisor.nome = "Enfermagem Revisora (QA)"
        await db.commit()
        r = await client.post(ADM + registro["id"] + "/estornar", json={"motivo": "Residente errado"},
                              headers=c5.h._auth_headers(revisor, scope="ilpi", ilpi_id=ilpi.id))
        assert r.status_code == 200, r.text

        [lido] = (await client.get(ADM, headers=headers, params={"dose_prevista_id": doses[0]["id"]})).json()
        assert lido["anulada"] is True and lido["estornado_em"]
        assert lido["estornado_por_nome"] == "Enfermagem Revisora (QA)"
        assert lido["executor_nome"] == user.nome
        [trilha] = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "administracoes.estornar", m.Auditoria.registro_id == registro["id"]))).all()
        assert trilha.usuario_id == revisor.id and trilha.ilpi_id == ilpi.id
        assert json.loads(trilha.valores_posteriores)["motivo_estorno"] == "Residente errado"
    asyncio.run(c5.h._with_client(c5_db, scenario))
