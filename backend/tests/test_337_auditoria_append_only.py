"""#337: trilha de auditoria no CRUD de cadastro e tabela ``auditoria`` append-only.

1. POST/PUT de residentes, familiares e documentos gravam ``Auditoria`` com
   antes/depois, autor e tenant da sessao (nunca do payload).
2. Migration 039: UPDATE/DELETE/TRUNCATE em ``auditoria`` falham no banco
   (SQLite e PostgreSQL descartaveis), downgrade remove so os gatilhos.
"""

import asyncio
import json
import os

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from .banco_modelo import migrar_de_modelo
from .test_d3_admissao import ALL, DOMAIN, _client, _setup
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.infrastructure import models as m
from .revisoes import ESQUEMA_DOS_MODELOS

ANTES = "038_alerta_encerramento_saida"
HEAD = "039_auditoria_append_only"
CADASTRO = ALL | DOMAIN | {"residentes:atualizar", "familiares:ler", "familiares:criar", "familiares:atualizar"}


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    # A API precisa do schema que os modelos mapeiam (tests/revisoes.py), que ja
    # inclui as colunas do portal em `familiares` (036) e o gatilho da 039.
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _trilha(db, acao, registro_id):
    return (await db.scalars(select(m.Auditoria).where(
        m.Auditoria.acao == acao, m.Auditoria.registro_id == registro_id,
    ))).all()


# ---- 1. CRUD de cadastro deixa trilha ----

def test_residente_criar_e_atualizar_auditados(api_db):
    async def op(client, db):
        tenant, user, _, _, h = await _setup(db, permissions=CADASTRO)
        # #344 (D6): `alergias` saiu do contrato de escrita; a trilha usa `restricoes`.
        outro = "00000000-0000-4000-8000-000000000337"
        r = await client.post("/api/residentes/", headers=h, json={
            "nome": "Maria Auditada", "data_nascimento": "1940-05-01",
            "restricoes": "sem lactose", "instituicao_id": outro,
        })
        assert r.status_code == 201, r.text
        rid = r.json()["id"]

        [criar] = await _trilha(db, "residentes.criar", rid)
        assert criar.entidade == "residentes"
        assert criar.usuario_id == user.id and criar.ilpi_id == tenant.id
        assert criar.valores_anteriores is None
        posteriores = json.loads(criar.valores_posteriores)
        assert posteriores["restricoes"] == "sem lactose"
        # Tenant do payload foi ignorado: a trilha registra o da sessao.
        assert posteriores["instituicao_id"] == tenant.id

        r = await client.put(f"/api/residentes/{rid}", headers=h, json={"restricoes": "sem lactose, sem gluten", "nome": ""})
        assert r.status_code == 200, r.text
        [atualizar] = await _trilha(db, "residentes.atualizar", rid)
        assert json.loads(atualizar.valores_anteriores) == {"restricoes": "sem lactose"}
        # String vazia nao altera o campo, logo nao entra na trilha.
        assert json.loads(atualizar.valores_posteriores) == {"restricoes": "sem lactose, sem gluten"}
        assert atualizar.usuario_id == user.id and atualizar.ilpi_id == tenant.id
    asyncio.run(_client(api_db, op))


def test_familiar_criar_e_atualizar_auditados(api_db):
    async def op(client, db):
        tenant, user, resident, _, h = await _setup(db, permissions=CADASTRO)
        r = await client.post("/api/familiares/", headers=h, json={
            "residente_id": resident.id, "nome": "Joao", "telefone": "1199999",
        })
        assert r.status_code == 201, r.text
        fid = r.json()["id"]
        [criar] = await _trilha(db, "familiares.criar", fid)
        assert json.loads(criar.valores_posteriores)["telefone"] == "1199999"

        r = await client.put(f"/api/familiares/{fid}", headers=h, json={"telefone": "1188888"})
        assert r.status_code == 200, r.text
        [atualizar] = await _trilha(db, "familiares.atualizar", fid)
        assert json.loads(atualizar.valores_anteriores) == {"telefone": "1199999"}
        assert json.loads(atualizar.valores_posteriores) == {"telefone": "1188888"}
        assert atualizar.ilpi_id == tenant.id
    asyncio.run(_client(api_db, op))


def test_documento_criar_e_atualizar_situacao_auditados(api_db):
    async def op(client, db):
        tenant, user, resident, _, h = await _setup(db, permissions=CADASTRO)
        r = await client.post("/api/documentos/", headers=h, json={
            "residente_id": resident.id, "tipo": "Identificacao", "obrigatorio": True,
        })
        assert r.status_code == 201, r.text
        did = r.json()["id"]
        assert len(await _trilha(db, "documentos.criar", did)) == 1

        # Caminho do UPDATE condicional (situacao): a trilha guarda o valor anterior.
        r = await client.put(f"/api/documentos/{did}", headers=h, json={"situacao": "rejeitado"})
        assert r.status_code == 200, r.text
        [atualizar] = await _trilha(db, "documentos.atualizar", did)
        assert json.loads(atualizar.valores_anteriores) == {"situacao": "pendente"}
        assert json.loads(atualizar.valores_posteriores) == {"situacao": "rejeitado"}
    asyncio.run(_client(api_db, op))


def test_falhas_nao_gravam_trilha(api_db):
    async def op(client, db):
        tenant, user, resident, _, h = await _setup(db, permissions=CADASTRO)
        # Transicao protegida recusada: nada muda, nada e auditado.
        r = await client.post("/api/documentos/", headers=h, json={"residente_id": resident.id, "tipo": "RG", "obrigatorio": False})
        did = r.json()["id"]
        r = await client.put(f"/api/documentos/{did}", headers=h, json={"situacao": "validado"})
        assert r.status_code == 422, r.text
        assert await _trilha(db, "documentos.atualizar", did) == []

        # PUT sem campo efetivo nao gera trilha vazia.
        r = await client.put(f"/api/residentes/{resident.id}", headers=h, json={"nome": "   "})
        assert r.status_code == 200, r.text
        assert await _trilha(db, "residentes.atualizar", resident.id) == []

        # Sem permissao de escrita: 403 e nenhuma trilha de criacao.
        leitor = await _setup(db, permissions={"residentes:ler"})
        r = await client.post("/api/residentes/", headers=leitor[4], json={"nome": "Negado", "data_nascimento": "1940-01-01"})
        assert r.status_code == 403, r.text
        total = await db.scalar(select(m.Auditoria.id).where(m.Auditoria.acao == "residentes.criar").limit(1))
        assert total is None
    asyncio.run(_client(api_db, op))


# ---- 2. Migration 039: auditoria append-only ----

async def _seed_auditoria(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-337', 'Auditoria')"))
    await connection.execute(text(
        "INSERT INTO auditoria (id, ilpi_id, acao, entidade, registro_id, valores_posteriores) "
        "VALUES ('a-337', 'i-337', 'residentes.criar', 'residentes', 'r-337', '{}')"
    ))


def test_039_bloqueia_update_delete_e_substituicao(migration_db):
    _migrate(migration_db, HEAD)

    async def verify(connection):
        await _seed_auditoria(connection)
        mutations = [
            "UPDATE auditoria SET acao = 'adulterada' WHERE id = 'a-337'",
            "UPDATE auditoria SET valores_posteriores = NULL",
            "DELETE FROM auditoria WHERE id = 'a-337'",
            "DELETE FROM auditoria",
        ]
        if connection.dialect.name == "sqlite":
            mutations.append(
                "INSERT OR REPLACE INTO auditoria (id, acao) VALUES ('a-337', 'substituida')"
            )
        else:
            mutations.append("TRUNCATE auditoria")
        for sql in mutations:
            with pytest.raises(DBAPIError, match="auditoria append-only"):
                async with connection.begin_nested():
                    await connection.execute(text(sql))
        # INSERT novo continua permitido: a trilha so cresce.
        await connection.execute(text("INSERT INTO auditoria (id, acao) VALUES ('a-338', 'familiares.criar')"))
        linhas = (await connection.execute(text("SELECT id, acao FROM auditoria ORDER BY id"))).all()
        assert [tuple(linha) for linha in linhas] == [("a-337", "residentes.criar"), ("a-338", "familiares.criar")]
    asyncio.run(_connection(migration_db, verify))


def test_039_upgrade_preserva_trilha_e_downgrade_remove_gatilhos(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed_auditoria))
    _migrate(migration_db, HEAD)

    async def intacta(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == HEAD
        assert (await connection.execute(text("SELECT acao FROM auditoria WHERE id = 'a-337'"))).scalar_one() == "residentes.criar"
    asyncio.run(_connection(migration_db, intacta))

    _migrate(migration_db, ANTES, "downgrade")

    async def sem_gatilho(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        await connection.execute(text("UPDATE auditoria SET acao = 'livre' WHERE id = 'a-337'"))
        assert (await connection.execute(text("SELECT count(*) FROM auditoria"))).scalar_one() == 1
    asyncio.run(_connection(migration_db, sem_gatilho))

    _migrate(migration_db, HEAD)
