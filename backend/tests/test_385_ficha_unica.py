"""#385 (pós-QA E2.6): ficha única — trocar perfil, conselho exigido pela profissão.

Aceite: o Gestor troca o André para Médico sem recriar o usuário nem gerar senha;
a auditoria registra antes e depois; "Enfermeira" pede COREN.
"""
import asyncio
import json

import pytest
from sqlalchemy import select

from .test_379_matriz_permissoes import _ilpi_e_equipe, api_db  # noqa: F401 (fixture)
from .test_d2_rotina import _headers
from .test_d3_admissao import _client
from src.application.profissoes import conselho_da_profissao
from src.infrastructure import models as m


async def _perfil(db, ilpi, chave):
    return (await db.scalars(select(m.Perfil).where(m.Perfil.ilpi_id == ilpi.id, m.Perfil.chave == chave))).one()


def test_gestor_troca_perfil_sem_recriar_nem_gerar_senha(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        andre = equipe["cuidador"]
        hash_antes = andre.password_hash
        hg = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        medico = await _perfil(db, ilpi, "medico")
        cuidador = await _perfil(db, ilpi, "cuidador")

        r = await client.put(f"/api/usuarios/{andre.id}/perfil", headers=hg, json={"perfil_id": medico.id})
        assert r.status_code == 200, r.text
        assert r.json()["perfil_nome"] == medico.nome and "senha_temporaria" not in r.json()

        await db.refresh(andre)
        assert andre.password_hash == hash_antes
        vinculos = {v.perfil_id: v.situacao for v in (await db.scalars(select(m.UsuarioIlpiPerfil).where(
            m.UsuarioIlpiPerfil.usuario_id == andre.id))).all()}
        assert vinculos == {cuidador.id: "inativo", medico.id: "ativo"}
        aud = (await db.scalars(select(m.Auditoria).where(m.Auditoria.acao == "usuario.perfil_trocado"))).one()
        assert json.loads(aud.valores_anteriores)["perfis"] == [cuidador.nome]
        assert json.loads(aud.valores_posteriores)["perfis"] == [medico.nome]
        assert aud.usuario_id == equipe["ilpi_admin"].id
        # A ficha lista o perfil ativo da pessoa.
        lista = {u["id"]: u for u in (await client.get("/api/usuarios/", headers=hg)).json()}
        assert lista[andre.id]["perfis"] == [{"id": medico.id, "nome": medico.nome}]

        # Mesmo perfil: nada a trocar. Voltar ao antigo reativa o vínculo, sem duplicar.
        r = await client.put(f"/api/usuarios/{andre.id}/perfil", headers=hg, json={"perfil_id": medico.id})
        assert r.status_code == 409, r.text
        r = await client.put(f"/api/usuarios/{andre.id}/perfil", headers=hg, json={"perfil_id": cuidador.id})
        assert r.status_code == 200, r.text
        assert len((await db.scalars(select(m.UsuarioIlpiPerfil).where(
            m.UsuarioIlpiPerfil.usuario_id == andre.id))).all()) == 2
    asyncio.run(_client(api_db, operation))


def test_troca_de_perfil_negada_a_si_mesmo_a_outra_ilpi_e_sem_permissao(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        outra, equipe_b = await _ilpi_e_equipe(db)
        hg = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        medico = await _perfil(db, ilpi, "medico")
        r = await client.put(f"/api/usuarios/{equipe['ilpi_admin'].id}/perfil", headers=hg, json={"perfil_id": medico.id})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "TROCA_PROPRIO_PERFIL", r.text
        # Pessoa de outra ILPI não existe para este gestor.
        r = await client.put(f"/api/usuarios/{equipe_b['cuidador'].id}/perfil", headers=hg, json={"perfil_id": medico.id})
        assert r.status_code == 404, r.text
        # Perfil de outra ILPI não serve.
        medico_b = await _perfil(db, outra, "medico")
        r = await client.put(f"/api/usuarios/{equipe['cuidador'].id}/perfil", headers=hg, json={"perfil_id": medico_b.id})
        assert r.status_code == 403, r.text
        # Sem usuarios:atribuir_perfil.
        he = _headers(equipe["enfermagem"], ilpi_id=ilpi.id)
        r = await client.put(f"/api/usuarios/{equipe['cuidador'].id}/perfil", headers=he, json={"perfil_id": medico.id})
        assert r.status_code == 403, r.text
    asyncio.run(_client(api_db, operation))


@pytest.mark.parametrize("profissao,conselho", [
    ("Enfermeira", "COREN"), ("Enfermeiro(a)", "COREN"), ("Técnica de enfermagem", "COREN"),
    ("Médico(a)", "CRM"), ("médica", "CRM"), ("Fisioterapeuta", "CREFITO"), ("Nutricionista", "CRN"),
    ("Psicóloga", "CRP"), ("Assistente social", "CRESS"), ("Farmacêutica", "CRF"),
    ("Cuidador(a)", None), ("Administrativo", None), ("", None), (None, None),
])
def test_conselho_da_profissao(profissao, conselho):
    assert conselho_da_profissao(profissao) == conselho


def test_enfermeira_pede_coren_e_recebe_o_conselho_certo(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        hg = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        r = await client.post("/api/funcionarios/", headers=hg, json={"nome": "Carla", "profissao": "Enfermeira"})
        assert r.status_code == 422 and "COREN" in r.json()["detail"]["message"], r.text
        r = await client.post("/api/funcionarios/", headers=hg, json={
            "nome": "Carla", "profissao": "Enfermeira", "conselho_profissional": "CRM",
            "numero_conselho": "1", "uf_conselho": "SP"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "CONSELHO_DIFERENTE_DA_PROFISSAO", r.text
        r = await client.post("/api/funcionarios/", headers=hg, json={
            "nome": "Carla", "profissao": "Enfermeira", "numero_conselho": "123", "uf_conselho": "sp"})
        assert r.status_code == 201 and r.json()["conselho_profissional"] == "COREN", r.text
        # Profissão não regulamentada não pede conselho.
        r = await client.post("/api/funcionarios/", headers=hg, json={"nome": "Rosa", "profissao": "Cuidadora"})
        assert r.status_code == 201, r.text
    asyncio.run(_client(api_db, operation))
