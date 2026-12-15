"""#374 (pós-QA E1.7/E1.8): faixa de segurança e coerência do grau de dependência.

- E1.7: alergia mostra quem registrou (``autor_nome``); perfis clínicos (P7)
  leem alergias e grau (migration 050).
- E1.8 (P8 = avisar; só Katz): a Katz calculada sugere o grau; escolha
  diferente pede ciência explícita (409 sem ela); avaliação que não é Katz
  não origina grau (422).

Somente bancos descartáveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
import json

from sqlalchemy import select, text

from src.application import escalas
from src.infrastructure import models as m

from .test_339_estorno_avaliacao_sinal_vital import _ilpi, _trilha, api_db  # noqa: F401 (fixture)
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection

CLINICO = {"residentes:ler", "avaliacoes:ler", "avaliacoes:criar", "grau_dependencia:ler", "grau_dependencia:criar",
           "alergias:ler", "alergias:registrar"}
KATZ_4_DEPENDENTES = {"banho": "dependente", "vestir": "dependente", "higiene": "dependente",
                      "transferencia": "dependente", "continencia": "independente", "alimentacao": "independente"}


def test_grau_sugerido_pela_katz():
    assert escalas.grau_sugerido_katz(6) == ("Grau I", 0)
    assert escalas.grau_sugerido_katz(5) == ("Grau II", 1)
    assert escalas.grau_sugerido_katz(3) == ("Grau II", 3)
    assert escalas.grau_sugerido_katz(2) == ("Grau III", 4)
    assert escalas.grau_sugerido_katz(0) == ("Grau III", 6)
    assert escalas.grau_sugerido_katz(None) == (None, None)
    assert escalas.grau_sugerido_katz(7) == (None, None)


def test_alergia_mostra_quem_registrou(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, "ILPI 374 alergia", permissions=CLINICO)
        r = await client.post("/api/alergias/", headers=h, json={
            "residente_id": res.id, "tipo": "medicamento", "substancia": "Dipirona", "gravidade": "grave"})
        assert r.status_code == 201, r.text
        assert r.json()["autor_nome"] == user.nome and r.json()["created_at"]
        lista = (await client.get("/api/alergias/", headers=h, params={"residente_id": res.id})).json()
        assert [(a["substancia"], a["autor_nome"]) for a in lista] == [("Dipirona", user.nome)]
    asyncio.run(_client(api_db, op))


def test_katz_sugere_grau_e_divergencia_pede_ciencia(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, "ILPI 374 grau", permissions=CLINICO)
        r = await client.post("/api/avaliacoes/", headers=h, json={
            "residente_id": res.id, "instrumento_codigo": "katz", "respostas": KATZ_4_DEPENDENTES})
        assert r.status_code == 201, r.text
        katz = r.json()
        assert (katz["origina_grau"], katz["grau_sugerido"], katz["avd_dependentes"]) == (True, "Grau III", 4)

        base = {"residente_id": res.id, "origem": "avaliacao", "avaliacao_id": katz["id"], "justificativa": "Cognição preservada"}
        r = await client.post("/api/graus-dependencia/", headers=h, json={**base, "classificacao": "Grau II"})
        assert r.status_code == 409
        detalhe = r.json()["detail"]
        assert detalhe["code"] == "GRAU_DIVERGENTE" and detalhe["grau_sugerido"] == "Grau III"
        assert "4 atividades com dependência" in detalhe["message"]
        assert (await db.scalars(select(m.GrauDependencia).where(m.GrauDependencia.residente_id == res.id))).first() is None

        r = await client.post("/api/graus-dependencia/", headers=h, json={
            **base, "classificacao": "Grau II", "ciente_divergencia": True})
        assert r.status_code == 201, r.text
        trilha = await _trilha(db, "graus_dependencia.criar", r.json()["id"])
        auditado = json.loads(trilha[0].valores_posteriores)
        assert auditado["grau_sugerido"] == "Grau III" and auditado["divergente"] is True

        # Igual ao sugerido: um passo só, sem ciência.
        r = await client.post("/api/graus-dependencia/", headers=h, json={**base, "classificacao": "Grau III"})
        assert r.status_code == 201, r.text
    asyncio.run(_client(api_db, op))


def test_avaliacao_que_nao_e_katz_nao_origina_grau(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, "ILPI 374 lawton", permissions=CLINICO)
        respostas = {i["codigo"]: "com_ajuda" for i in escalas.CATALOGO["lawton"]["itens"]}
        r = await client.post("/api/avaliacoes/", headers=h, json={
            "residente_id": res.id, "instrumento_codigo": "lawton", "respostas": respostas})
        assert r.status_code == 201, r.text
        lawton = r.json()
        assert (lawton["origina_grau"], lawton["grau_sugerido"]) == (False, None)
        r = await client.post("/api/graus-dependencia/", headers=h, json={
            "residente_id": res.id, "origem": "avaliacao", "avaliacao_id": lawton["id"],
            "classificacao": "Grau II", "justificativa": "Teste"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "GRAU_SO_KATZ"
    asyncio.run(_client(api_db, op))


def test_perfis_clinicos_leem_alergia_e_grau(api_db):
    async def op(conn):
        async def chaves(perfil):
            return set((await conn.execute(text(
                "SELECT pm.chave FROM perfis p JOIN perfil_permissoes pp ON pp.perfil_id = p.id "
                "JOIN permissoes pm ON pm.id = pp.permissao_id WHERE p.chave = :c AND p.ilpi_id IS NULL"),
                {"c": perfil})).scalars().all())
        assert "alergias:ler" in await chaves("fisioterapeuta")
        assert {"alergias:ler", "grau_dependencia:ler"} <= await chaves("psicologo")
    asyncio.run(_connection(api_db, op))
