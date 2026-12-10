"""#361 (Sprint 3, Issue A): leito em higienizacao e alerta de leitos acima da capacidade.

1. ``higienizacao``: aceita no PUT e no CHECK; leito em higienizacao nao recebe
   residente (alocar/transferencia exigem ``livre``); conta como indisponivel.
2. ``leitos_acima_capacidade``: institucional, so com ``quartos_leitos:ler``,
   capacidade nula nao alerta, some quando a conta volta a caber, sem vazar
   entre ILPIs; fica fora da passagem de plantao.
3. ``GET /quartos_leitos/capacidade``: mesma conta, mesmo gate.
4. Migration 045: CHECK ampliada, dados preservados, downgrade recusa higienizacao.

Somente bancos descartaveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
import os

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from .banco_modelo import migrar_de_modelo
from .revisoes import ESQUEMA_DOS_MODELOS
from .test_alertas_gestor import _alertas, _gestor, _por_regra, _residente
from .test_d2_rotina import _headers, _new_id
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.application import alertas, passagem
from src.infrastructure import models as m

ANTES = "044_escore_avaliacao"
HEAD = "045_leito_higienizacao"
LEITOS = {"alertas:ler", "residentes:ler", "quartos_leitos:ler", "quartos_leitos:criar", "quartos_leitos:atualizar"}
REGRA = "leitos_acima_capacidade"


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


def _run(ref, operation):
    asyncio.run(_client(ref, operation))


def _leito(ilpi_id, quarto, leito="A", situacao="livre"):
    return m.QuartoLeito(id=_new_id(), instituicao_id=ilpi_id, quarto=quarto, leito=leito, situacao=situacao)


def test_higienizacao_por_edicao_bloqueia_alocacao_e_conta_como_indisponivel(api_db):
    async def op(client, db):
        ilpi, _, h = await _gestor(db, "ILPI 361", permissions=LEITOS)
        res = await _residente(db, ilpi.id, "Rosa Sintetica")
        alvo, outro = _leito(ilpi.id, "101"), _leito(ilpi.id, "102")
        db.add_all([alvo, outro])
        await db.commit()

        r = await client.put(f"/api/quartos_leitos/{alvo.id}", headers=h, json={"situacao": "higienizacao"})
        assert r.status_code == 200, r.text
        assert r.json()["situacao"] == "higienizacao"

        r = await client.post(f"/api/quartos_leitos/{alvo.id}/alocar", headers=h, json={"residente_id": res.id})
        assert r.status_code in (400, 409), r.text
        # Transferir para leito em higienizacao tambem e recusado.
        r = await client.post(f"/api/quartos_leitos/{outro.id}/alocar", headers=h, json={"residente_id": res.id})
        assert r.status_code == 200, r.text
        r = await client.post("/api/quartos_leitos/transferencia", headers=h,
                              json={"residente_id": res.id, "novo_leito_id": alvo.id})
        assert r.status_code in (400, 409), r.text

        # Leito ocupado nao vai para higienizacao por edicao (so `livre`).
        r = await client.put(f"/api/quartos_leitos/{outro.id}", headers=h, json={"situacao": "higienizacao"})
        assert r.status_code == 409, r.text

        r = await client.get("/api/dashboard/resumo", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["ocupacao"]["indisponiveis"] == 1

        # Fim da higienizacao: volta a livre e aceita residente.
        r = await client.put(f"/api/quartos_leitos/{alvo.id}", headers=h, json={"situacao": "livre"})
        assert r.status_code == 200, r.text

        r = await client.put(f"/api/quartos_leitos/{alvo.id}", headers=h, json={"situacao": "limpeza"})
        assert r.status_code == 422
    _run(api_db, op)


def test_alerta_capacidade_aparece_some_e_respeita_gate_e_tenant(api_db):
    async def op(client, db):
        ilpi, _, h = await _gestor(db, "ILPI cheia", permissions=LEITOS)
        outra, _, h_outra = await _gestor(db, "ILPI vizinha", permissions=LEITOS)
        _, _, h_sem = await _gestor(db, "ILPI sem leitos:ler", permissions={"alertas:ler", "residentes:ler"})
        db.add_all([_leito(ilpi.id, "1"), _leito(ilpi.id, "2"), _leito(ilpi.id, "3", situacao="higienizacao"),
                    _leito(ilpi.id, "4", situacao="inativo"), _leito(outra.id, "1"), _leito(outra.id, "2")])
        await db.commit()

        # Capacidade nula: sem alerta e sem "acima".
        assert _por_regra(await _alertas(client, h), REGRA) == []
        r = await client.get("/api/quartos_leitos/capacidade", headers=h)
        assert r.status_code == 200, r.text
        assert r.json() == {"capacidade": None, "leitos_ativos": 3, "acima": False}

        # 3 leitos nao inativos (higienizacao conta; inativo nao) > capacidade 2.
        await db.execute(update(m.Instituicao).where(m.Instituicao.id == ilpi.id).values(capacidade=2))
        await db.execute(update(m.Instituicao).where(m.Instituicao.id == outra.id).values(capacidade=5))
        await db.commit()
        itens = _por_regra(await _alertas(client, h), REGRA)
        assert len(itens) == 1
        item = itens[0]
        assert item["id"] == f"{REGRA}:{ilpi.id}" and item["residente_id"] is None
        assert (item["gravidade"], item["natureza"], item["categoria"]) == ("atencao", "pendencia", "ocupacao_equipe")
        assert item["detalhe"] == "3 leitos ativos para capacidade licenciada de 2 residentes."
        r = await client.get("/api/quartos_leitos/capacidade", headers=h)
        assert r.json() == {"capacidade": 2, "leitos_ativos": 3, "acima": True}

        # Outra ILPI (dentro da capacidade) nao ve nada; sem quartos_leitos:ler, nada.
        assert _por_regra(await _alertas(client, h_outra), REGRA) == []
        assert _por_regra(await _alertas(client, h_sem), REGRA) == []
        assert (await client.get("/api/quartos_leitos/capacidade", headers=h_sem)).status_code == 403

        # Igual a capacidade nao alerta: some pela fonte.
        await db.execute(update(m.Instituicao).where(m.Instituicao.id == ilpi.id).values(capacidade=3))
        await db.commit()
        assert _por_regra(await _alertas(client, h), REGRA) == []
    _run(api_db, op)


def test_regra_no_contrato_e_fora_da_passagem():
    assert alertas.NATUREZA[REGRA] == "pendencia"
    assert alertas.ORIGEM_DA_REGRA[REGRA] == {"quartos_leitos:ler"}
    assert REGRA in passagem.REGRAS_FORA_DA_PASSAGEM


async def _seed(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-361', 'ILPI 361')"))
    await connection.execute(text(
        "INSERT INTO quartos_leitos (id, instituicao_id, quarto, leito, capacidade, situacao) "
        "VALUES ('q-361', 'i-361', '101', 'A', 1, 'manutencao')"))


def test_045_amplia_check_preserva_dados_e_downgrade_recusa(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))

    async def recusa_antes(connection):
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text("UPDATE quartos_leitos SET situacao = 'higienizacao' WHERE id = 'q-361'"))
    asyncio.run(_connection(migration_db, recusa_antes))

    _migrate(migration_db, HEAD)

    async def depois(connection):
        assert (await connection.execute(text(
            "SELECT situacao FROM quartos_leitos WHERE id = 'q-361'"))).scalar_one() == "manutencao"
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text("UPDATE quartos_leitos SET situacao = 'limpeza' WHERE id = 'q-361'"))
        # Demais restricoes da tabela sobrevivem a recriacao (SQLite batch).
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text("UPDATE quartos_leitos SET capacidade = 2 WHERE id = 'q-361'"))
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text(
                    "INSERT INTO quartos_leitos (id, instituicao_id, quarto, leito, capacidade, situacao) "
                    "VALUES ('q-dup', 'i-361', '101', 'A', 1, 'livre')"))
        await connection.execute(text("UPDATE quartos_leitos SET situacao = 'higienizacao' WHERE id = 'q-361'"))
    asyncio.run(_connection(migration_db, depois))

    resultado = _migrate(migration_db, ANTES, "downgrade", success=False)
    assert "045 recusa downgrade" in resultado.stdout + resultado.stderr

    async def libera(connection):
        await connection.execute(text("UPDATE quartos_leitos SET situacao = 'livre' WHERE id = 'q-361'"))
    asyncio.run(_connection(migration_db, libera))
    _migrate(migration_db, ANTES, "downgrade")

    async def voltou(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text("UPDATE quartos_leitos SET situacao = 'higienizacao' WHERE id = 'q-361'"))
    asyncio.run(_connection(migration_db, voltou))
    _migrate(migration_db, HEAD)
