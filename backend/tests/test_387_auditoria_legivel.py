"""#387 (pós-QA E2.7): auditoria legível.

Aceite: o filtro "estornar" acha os estornos; o detalhe dos sinais mostra os
valores; nenhum ID aparece onde há nome; filtros por pessoa, residente e período.
"""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from .test_379_matriz_permissoes import _ilpi_e_equipe, api_db  # noqa: F401 (fixture)
from .test_d2_rotina import _headers, _new_id
from .test_d3_admissao import _client
from src.application.auditoria_legivel import acoes_que_casam, rotulo_acao
from src.infrastructure import models as m


def test_rotulos_e_texto_parcial():
    assert rotulo_acao("sinais_vitais.estornar") == "Sinais vitais: estorno"
    assert rotulo_acao("acesso.negado") == "Acesso negado"
    assert rotulo_acao("usuario.perfil_trocado") == "Usuário: perfil trocado"
    assert rotulo_acao("coisa_nova.fazer_algo") == "Coisa nova: fazer algo"
    acoes = ["sinais_vitais.estornar", "avaliacoes.estornar", "sinais_vitais.criar", "auth.login"]
    assert acoes_que_casam("estornar", acoes) == ["sinais_vitais.estornar", "avaliacoes.estornar"]
    assert acoes_que_casam("estorno", acoes) == ["sinais_vitais.estornar", "avaliacoes.estornar"]
    assert acoes_que_casam("SINAIS", acoes) == ["sinais_vitais.estornar", "sinais_vitais.criar"]


def test_sinais_com_valores_nomes_e_filtros(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        res = m.Residente(id=_new_id(), instituicao_id=ilpi.id, nome="Maria Sintética", data_nascimento=date(1940, 1, 1))
        outra = m.Residente(id=_new_id(), instituicao_id=ilpi.id, nome="Joana Sintética", data_nascimento=date(1941, 1, 1))
        db.add_all([res, outra])
        await db.commit()
        he = _headers(equipe["enfermagem"], ilpi_id=ilpi.id)
        hg = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)

        r = await client.post("/api/sinais-vitais/", headers=he, json={
            "residente_id": res.id, "pressao_sistolica": 184, "pressao_diastolica": 88})
        assert r.status_code == 201, r.text
        sinal_id = r.json()["id"]
        r = await client.post(f"/api/sinais-vitais/{sinal_id}/estornar", headers=he, json={
            "motivo": "Digitado errado", "substituto": {"pressao_sistolica": 148, "pressao_diastolica": 88}})
        assert r.status_code == 200, r.text
        assert r.json()["estornado"]["estornado_por_nome"] == equipe["enfermagem"].nome
        # D6: a lista mostra quem estornou; o corretivo aponta o original.
        lista = {x["id"]: x for x in (await client.get("/api/sinais-vitais/", headers=he, params={"residente_id": res.id})).json()}
        assert lista[sinal_id]["estornado_por_nome"] == equipe["enfermagem"].nome
        assert [x["substitui_id"] for x in lista.values() if x["id"] != sinal_id] == [sinal_id]
        r = await client.post("/api/sinais-vitais/", headers=he, json={"residente_id": outra.id, "temperatura": 36.5})
        assert r.status_code == 201, r.text

        # Criação guarda os valores medidos; o detalhe traz o nome da residente, não o ID.
        itens = (await client.get("/api/auditoria/", headers=hg, params={"acao": "sinais_vitais.criar"})).json()
        primeiro = next(i for i in itens if i["registro_id"] == sinal_id)
        campos = {d["campo"]: d for d in primeiro["detalhes"]}
        assert campos["pressao_sistolica"]["depois"] == 184 and campos["pressao_sistolica"]["rotulo"] == "Pressão sistólica"
        assert campos["residente_id"]["depois"] == "Maria Sintética" and campos["residente_id"]["rotulo"] == "Residente"
        assert primeiro["acao_rotulo"] == "Sinais vitais: criação"
        substituto = next(i for i in itens if any(d["campo"] == "substitui_id" for d in i["detalhes"]))
        assert {d["campo"]: d["depois"] for d in substituto["detalhes"]}["pressao_sistolica"] == 148

        # "estornar" acha o estorno, com quem estornou pelo nome.
        estornos = (await client.get("/api/auditoria/", headers=hg, params={"texto": "estornar"})).json()
        assert [i["acao"] for i in estornos] == ["sinais_vitais.estornar"]
        quem = {d["campo"]: d["depois"] for d in estornos[0]["detalhes"]}.get("estornado_por")
        assert quem == equipe["enfermagem"].nome
        assert (await client.get("/api/auditoria/", headers=hg, params={"texto": "estorno"})).json() == estornos

        # Residente por nome parcial; pessoa; período.
        da_maria = (await client.get("/api/auditoria/", headers=hg, params={"residente": "maria"})).json()
        assert {i["acao"] for i in da_maria} == {"sinais_vitais.criar", "sinais_vitais.estornar"}
        assert all(outra.id not in (i["valores_posteriores"] or "") for i in da_maria)
        assert (await client.get("/api/auditoria/", headers=hg, params={"residente": "ninguém"})).json() == []
        pessoas = (await client.get("/api/auditoria/pessoas", headers=hg)).json()
        assert {"id": equipe["enfermagem"].id, "nome": equipe["enfermagem"].nome} in pessoas
        da_enf = (await client.get("/api/auditoria/", headers=hg, params={"usuario_id": equipe["enfermagem"].id})).json()
        assert da_enf and all(i["usuario_nome"] == equipe["enfermagem"].nome for i in da_enf)
        futuro = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        assert (await client.get("/api/auditoria/", headers=hg, params={"de": futuro})).json() == []

        # Nenhum ID onde há nome: residente, autor e quem estornou viram nomes.
        todos = (await client.get("/api/auditoria/", headers=hg, params={"limit": 200})).json()
        ids_conhecidos = {res.id, outra.id, *(u.id for u in equipe.values())}
        for item in todos:
            for d in item["detalhes"]:
                assert d["antes"] not in ids_conhecidos and d["depois"] not in ids_conhecidos, (item["acao"], d)
    asyncio.run(_client(api_db, operation))
