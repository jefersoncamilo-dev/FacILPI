"""#389 (pós-QA E2.8): negativa na entrada da tela fica na auditoria.

Só registra quando a sessão de fato não tem a permissão da tela; ninguém forja
negativa para quem pode. Tela fora da lista: 422.
"""
import asyncio
import json

from sqlalchemy import select

from .test_379_matriz_permissoes import _ilpi_e_equipe, api_db  # noqa: F401 (fixture)
from .test_d2_rotina import _headers
from .test_d3_admissao import _client
from src.infrastructure import models as m


def test_negativa_de_tela_registrada_so_para_quem_nao_pode(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        adm = equipe["administrativo"]
        ha = _headers(adm, ilpi_id=ilpi.id)
        assert "prescricoes:ler" not in (await client.get("/api/auth/permissoes", headers=ha)).json()["permissoes"]
        for tela in ("/medicacao", "/pia"):
            r = await client.post("/api/auditoria/negativa", headers=ha, json={"tela": tela})
            assert r.status_code == 204, r.text
        negativas = [json.loads(a.valores_posteriores) for a in (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "acesso.negado", m.Auditoria.usuario_id == adm.id))).all()]
        assert {(n["rota"], n["permissao"], n["metodo"], n["perfil"]) for n in negativas} == {
            ("/medicacao", "prescricoes:ler", "ABRIR_TELA", "administrativo"),
            ("/pia", "pia:ler", "ABRIR_TELA", "administrativo")}

        # Quem pode abrir a tela não ganha negativa forjada.
        hm = _headers(equipe["medico"], ilpi_id=ilpi.id)
        assert (await client.post("/api/auditoria/negativa", headers=hm, json={"tela": "/medicacao"})).status_code == 204
        assert (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "acesso.negado", m.Auditoria.usuario_id == equipe["medico"].id))).all() == []

        # Só telas conhecidas.
        assert (await client.post("/api/auditoria/negativa", headers=ha, json={"tela": "/qualquer"})).status_code == 422

        # O gestor vê a negativa legível na auditoria.
        hg = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        itens = (await client.get("/api/auditoria/", headers=hg, params={"texto": "negado", "usuario_id": adm.id})).json()
        assert len(itens) == 2 and all(i["acao_rotulo"] == "Acesso negado" for i in itens)
        campos = {d["campo"]: d["depois"] for d in itens[0]["detalhes"]}
        assert campos["metodo"] == "Abrir a tela" and campos["rota"] in ("/medicacao", "/pia")
    asyncio.run(_client(api_db, operation))
