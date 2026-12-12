"""#381 (pós-QA E2.1/E2.3): prescritor e autoria do PAIS vêm da sessão.

- Prescritor = funcionário do usuário logado, com o conselho do cadastro dele
  (completo ou nada); nome e CRM digitados no corpo são ignorados.
- O que a matriz já cobre (só Médico prescreve; só RT revisa e aprova) está em
  ``test_379_matriz_permissoes``; aqui, quem fica gravado.
"""
import asyncio

from sqlalchemy import select

from . import test_fase5a3b_sinais_vitais_rbac_tenant as h
from .test_c5_medicacao import MED, PRE, _post, _prescription, _setup, c5_db  # noqa: F401 (fixture)
from .test_c5_medicacao_migration import c5_migration_db  # noqa: F401 (fixture)
from src.infrastructure import models as m


def test_prescritor_e_quem_prescreve_com_conselho_do_cadastro(c5_db):
    async def scenario(client, db):
        ilpi, user, resident, headers = await _setup(db)
        func = (await db.scalars(select(m.Funcionario).where(m.Funcionario.usuario_id == user.id))).one()
        func.nome, func.profissao = "Dra. Beatriz Nunes", "Médica"
        func.conselho_profissional, func.numero_conselho, func.uf_conselho = "CRM", "123456", "sp"
        await db.commit()
        medicine = await _post(client, MED, headers, {"nome": "Metformina"})
        row = await _post(client, PRE, headers, _prescription(resident, medicine, prescritor_nome="Outro Nome",
                                                               prescritor_conselho="CRM", prescritor_numero="999",
                                                               prescritor_uf="RJ"))
        assert (row["prescritor_nome"], row["prescritor_categoria"]) == ("Dra. Beatriz Nunes", "Médica")
        assert (row["prescritor_conselho"], row["prescritor_numero"], row["prescritor_uf"]) == ("CRM", "123456", "SP")
        assert row["prescritor"] == "Dra. Beatriz Nunes"
        # Sem digitação: o corpo pode omitir o prescritor.
        corpo = _prescription(resident, medicine)
        for campo in ("prescritor_nome", "prescritor_categoria"):
            corpo.pop(campo)
        assert (await _post(client, PRE, headers, corpo))["prescritor_nome"] == "Dra. Beatriz Nunes"
        # Conselho incompleto no cadastro não vira meio CRM.
        func.uf_conselho = None
        await db.commit()
        assert (await _post(client, PRE, headers, corpo))["prescritor_conselho"] is None
    asyncio.run(h._with_client(c5_db, scenario))
