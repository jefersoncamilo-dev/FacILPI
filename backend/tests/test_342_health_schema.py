"""#342: /api/health acusa banco com schema atras do codigo.

A homologacao ficou 5 migrations atras do codigo publicado sem ninguem notar:
o health respondia "connected" fixo. Agora compara `alembic_version` com o head
das migrations do codigo, sem expor ids de revisao (endpoint publico).
"""

import asyncio
import os

import pytest
from sqlalchemy import text

from src import main
from .banco_modelo import migrar_de_modelo
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _ref, _url

ANTES = "040_estorno_avaliacao_sinal"


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def banco(request, tmp_path):
    return _ref(request, tmp_path)


def _health(ref, preparar=None):
    resultado = {}

    async def op(client, db):
        if preparar:
            await db.execute(text(preparar))
            await db.commit()
        r = await client.get("/api/health")
        resultado.update(status=r.status_code, corpo=r.json())

    asyncio.run(_client(ref, op))
    return resultado["status"], resultado["corpo"]


def _sem_revisao(corpo):
    heads, conhecidas = main._revisoes_do_codigo()
    assert not [v for v in corpo.values() if v in conhecidas or v in heads], corpo


def test_health_no_head_responde_ok(banco):
    migrar_de_modelo(_url(banco), "head")
    status, corpo = _health(banco)
    assert status == 200
    assert corpo == {"service": "FáciLPI", "status": "ok", "database": "ok", "schema": "ok"}
    _sem_revisao(corpo)


def test_health_banco_atras_do_codigo_responde_503(banco):
    migrar_de_modelo(_url(banco), ANTES)
    status, corpo = _health(banco)
    assert status == 503
    assert corpo == {"service": "FáciLPI", "status": "degraded", "database": "ok", "schema": "atrasado"}
    _sem_revisao(corpo)


def test_health_banco_sem_migrations_responde_503(banco):
    status, corpo = _health(banco)  # banco novo/resetado: sem alembic_version
    assert status == 503 and corpo["schema"] == "atrasado"


def test_health_banco_a_frente_do_codigo_responde_ok_adiantado(banco):
    # Runbook: a migration nova entra na homologacao ANTES do merge.
    migrar_de_modelo(_url(banco), "head")
    status, corpo = _health(banco, "UPDATE alembic_version SET version_num = '999_migration_futura'")
    assert status == 200
    assert corpo["status"] == "ok" and corpo["schema"] == "adiantado"
    assert "999_migration_futura" not in str(corpo)
