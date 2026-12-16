"""Pós-QA E5.3: Agenda com criação de compromissos (P26, padrão "só esses perfis e RT").

Aceite: a Assistente Social agenda a reunião familiar (tipo, data e hora,
participantes, observação) e ela aparece na agenda da residente. Enfermagem,
Médico, Administrativo e Gestor não criam; concluir e cancelar seguem com
``agenda:gerenciar``.
"""

import asyncio
from datetime import date

from sqlalchemy import text

from src.application.security import vedada_ao_perfil
from src.infrastructure import models as m
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_complementares import _cenario, _roda, banco  # noqa: F401
from .test_operacao_escala import _template, _usuario

AGENDAM = ("assistente_social", "fisioterapeuta", "nutricionista", "psicologo", "responsavel_tecnico")
NAO_AGENDAM = ("ilpi_admin", "administrativo", "enfermagem", "medico", "cuidador")


def test_matriz_quem_cria_compromisso():
    for perfil in AGENDAM:
        assert not vedada_ao_perfil(perfil, "agenda:criar"), perfil
    for perfil in NAO_AGENDAM:
        assert vedada_ao_perfil(perfil, "agenda:criar"), perfil
    # Perfil criado pela ILPI segue o que ela conceder.
    assert not vedada_ao_perfil("perfil_personalizado", "agenda:criar")
    # Concluir e cancelar não mudam.
    assert not vedada_ao_perfil("enfermagem", "agenda:gerenciar")


def test_assistente_social_agenda_reuniao_familiar_e_aparece_na_agenda_da_residente(banco):
    async def op(client, db):
        a, b, ra, rb = await _cenario(client, db)
        maria = m.Residente(instituicao_id=a.id, nome="Maria", situacao="Ativo", data_nascimento=date(1938, 3, 2))
        db.add(maria)
        await db.commit()
        headers = {}
        for chave in AGENDAM + NAO_AGENDAM:
            _, headers[chave] = await _usuario(db, a, await _template(db, chave), chave, f"{chave} Sint")
        h_as = headers["assistente_social"]

        corpo = {"residente_id": maria.id, "tipo": "reuniao_familiar", "motivo": "Reunião sobre a adaptação",
                 "inicio_em": "2030-01-10T17:00:00Z", "participantes": "Filha Ana, psicóloga", "observacao": "Trazer documentos"}
        r = await client.post("/api/agenda/", headers=h_as, json=corpo)
        assert r.status_code == 201, r.text
        ev = r.json()
        assert (ev["tipo"], ev["participantes"], ev["observacao"]) == ("reuniao_familiar", "Filha Ana, psicóloga", "Trazer documentos")

        da_maria = (await client.get("/api/agenda/", headers=headers["enfermagem"], params={"residente_id": maria.id})).json()
        assert [(e["id"], e["tipo"]) for e in da_maria] == [(ev["id"], "reuniao_familiar")]
        assert (await client.get("/api/agenda/", headers=h_as, params={"residente_id": ra})).json() == []

        for chave in AGENDAM[1:]:
            r = await client.post("/api/agenda/", headers=headers[chave], json={**corpo, "tipo": "atendimento"})
            assert r.status_code == 201, (chave, r.text)
        for chave in NAO_AGENDAM:
            r = await client.post("/api/agenda/", headers=headers[chave], json=corpo)
            assert r.status_code == 403, (chave, r.text)

        # Tipo fora da lista não entra.
        assert (await client.post("/api/agenda/", headers=h_as, json={**corpo, "tipo": "festa"})).status_code == 422

        # Quem agenda encerra; Enfermagem segue concluindo e cancelando.
        r = await client.post(f"/api/agenda/{ev['id']}/cancelar", headers=h_as, json={"texto": "Família remarcou"})
        assert r.status_code == 200 and r.json()["situacao"] == "cancelado", r.text
        outro = (await client.post("/api/agenda/", headers=h_as, json=corpo)).json()["id"]
        r = await client.post(f"/api/agenda/{outro}/concluir", headers=headers["enfermagem"], json={"texto": "Feita"})
        assert r.status_code == 200, r.text

        # Outra ILPI: 404 sem revelar existência.
        _, h_b = await _usuario(db, b, await _template(db, "assistente_social"), "assistente_social", "AS B")
        assert (await client.post("/api/agenda/", headers=h_b, json=corpo)).status_code == 404
        assert (await client.post(f"/api/agenda/{outro}/cancelar", headers=h_b, json={"texto": "x"})).status_code == 404
    _roda(banco, op)


def test_061_concede_criar_e_gerenciar(migration_db):
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "061_agenda_compromissos")
    por_chave: dict[str, set[str]] = {}

    async def ler(conn):
        rows = await conn.execute(text(
            "SELECT DISTINCT p.chave, pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "JOIN permissoes p ON p.id = pp.permissao_id WHERE p.modulo = 'agenda'"))
        for permissao, perfil in rows:
            por_chave.setdefault(permissao, set()).add(perfil)
    asyncio.run(_connection(migration_db, ler))
    assert por_chave["agenda:criar"] == set(AGENDAM) | {"ilpi_admin"}
    assert set(AGENDAM) <= por_chave["agenda:gerenciar"]

