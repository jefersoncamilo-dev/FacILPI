"""#335: limites de paginacao (skip/limit) nas listagens.

Duas camadas:
- estrutural, pelo OpenAPI: TODA rota com `skip`/`limit` declara minimo e maximo.
  Pega tambem rota nova que nascer sem limite;
- HTTP, parametrizado pelas 15 rotas corrigidas: fora da faixa -> 422, teto -> 200.

A validacao acontece antes de qualquer consulta, entao o motor do banco nao muda
o resultado; o banco e SQLite descartavel por modulo. Nenhum teste toca
storage/app.db.
"""

from __future__ import annotations

import asyncio
import pathlib
import sys
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from tests.db_safety import run_alembic

ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from src import main  # noqa: E402
from src.infrastructure import models as m  # noqa: E402

from .test_fase5a3b_sinais_vitais_rbac_tenant import (  # noqa: E402
    _auth_headers,
    _create_ilpi_user,
    _create_platform_user,
    _with_client,
)

LIMITE_MAXIMO = 500

# (rota, escopo da sessao). As 15 rotas que estavam com `skip: int = 0` e
# `limit: int = 100` sem faixa.
ROTAS_CORRIGIDAS = [
    ("/api/residentes/", "ilpi"),
    ("/api/familiares/", "ilpi"),
    ("/api/documentos/", "ilpi"),
    ("/api/avaliacoes/", "ilpi"),
    ("/api/graus-dependencia/", "ilpi"),
    ("/api/sinais-vitais/", "ilpi"),
    ("/api/intercorrencias/", "ilpi"),
    ("/api/instituicoes/", "ilpi"),
    ("/api/perfis/", "ilpi"),
    ("/api/funcionarios/", "ilpi"),
    ("/api/usuarios/", "ilpi"),
    ("/api/quartos_leitos/", "ilpi"),
    ("/api/ausencias/", "ilpi"),
    ("/api/ocupacao_historico/", "ilpi"),
    ("/api/platform/instituicoes", "global"),
]

FORA_DA_FAIXA = [
    pytest.param({"limit": -1}, id="limit-negativo"),
    pytest.param({"limit": 0}, id="limit-zero"),
    pytest.param({"limit": LIMITE_MAXIMO + 1}, id="limit-acima-do-teto"),
    pytest.param({"skip": -1}, id="skip-negativo"),
]


# ------------------------------------------------------------ estrutural ----

def _parametros_de_paginacao():
    esquema = main.app.openapi()
    for caminho, operacoes in esquema["paths"].items():
        for metodo, operacao in operacoes.items():
            for parametro in operacao.get("parameters", []):
                if parametro.get("in") == "query" and parametro["name"] in {"skip", "limit"}:
                    yield f"{metodo.upper()} {caminho} {parametro['name']}", parametro["schema"]


def test_openapi_lista_as_rotas_corrigidas():
    vistos = {nome.rsplit(" ", 1)[0] for nome, _ in _parametros_de_paginacao()}
    for rota, _ in ROTAS_CORRIGIDAS:
        assert f"GET {rota}" in vistos


def test_toda_rota_com_skip_ou_limit_declara_faixa():
    sem_faixa = []
    for nome, schema in _parametros_de_paginacao():
        if nome.endswith(" skip"):
            if schema.get("minimum") != 0:
                sem_faixa.append(nome)
        elif schema.get("minimum") != 1 or "maximum" not in schema:
            sem_faixa.append(nome)
    assert sem_faixa == []


@pytest.mark.parametrize(("rota", "_escopo"), ROTAS_CORRIGIDAS, ids=[r for r, _ in ROTAS_CORRIGIDAS])
def test_rotas_corrigidas_usam_o_padrao_de_500(rota, _escopo):
    esquema = main.app.openapi()["paths"][rota]["get"]["parameters"]
    por_nome = {p["name"]: p["schema"] for p in esquema}
    assert por_nome["skip"]["minimum"] == 0
    assert por_nome["limit"]["minimum"] == 1
    assert por_nome["limit"]["maximum"] == LIMITE_MAXIMO
    # O padrao continua 100: nenhuma tela muda de comportamento.
    assert por_nome["limit"]["default"] == 100


# ------------------------------------------------------------------ HTTP ----

@pytest.fixture(scope="module")
def banco_335(tmp_path_factory) -> pathlib.Path:
    caminho = tmp_path_factory.mktemp("i335") / "i335.db"
    url = f"sqlite+aiosqlite:///{caminho.resolve().as_posix()}"
    resultado = run_alembic(url, "upgrade", "head")
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    return caminho


async def _cabecalhos(db, escopo: str) -> dict[str, str]:
    """Sessao com todas as permissoes do catalogo: o teste e de faixa, nao de RBAC."""
    if escopo == "global":
        usuario = await _create_platform_user(db)
        await db.commit()
        return _auth_headers(usuario, scope="global")
    sufixo = uuid.uuid4().hex[:8]
    ilpi = m.Instituicao(
        id=str(uuid.uuid4()),
        razao_social=f"ILPI 335 {sufixo}",
        situacao="ativa",
        created_at=datetime.now(timezone.utc),
    )
    chaves = set((await db.execute(select(m.Permissao.chave))).scalars().all())
    usuario = await _create_ilpi_user(db, ilpi, permissions=chaves, profile_key=f"i335_{sufixo}")
    await db.commit()
    return _auth_headers(usuario, scope="ilpi", ilpi_id=ilpi.id)


@pytest.mark.parametrize("parametros", FORA_DA_FAIXA)
@pytest.mark.parametrize(("rota", "escopo"), ROTAS_CORRIGIDAS, ids=[r for r, _ in ROTAS_CORRIGIDAS])
def test_paginacao_fora_da_faixa_responde_422(banco_335, rota, escopo, parametros):
    async def cenario(client, db):
        headers = await _cabecalhos(db, escopo)
        # Controle: a mesma sessao lista normalmente no teto.
        ok = await client.get(rota, headers=headers, params={"limit": LIMITE_MAXIMO})
        assert ok.status_code == 200, ok.text
        resposta = await client.get(rota, headers=headers, params=parametros)
        assert resposta.status_code == 422, resposta.text
        (nome,) = parametros
        assert [d["loc"] for d in resposta.json()["detail"]] == [["query", nome]]

    asyncio.run(_with_client(banco_335, cenario))


def test_intercorrencias_mantem_o_teto_de_100(banco_335):
    """O frontend avisa truncamento a partir de 100 (INTERCORRENCIAS_LIMIT_PADRAO)."""
    async def cenario(client, db):
        headers = await _cabecalhos(db, "ilpi")
        residente = (await client.post(
            "/api/residentes/",
            headers=headers,
            json={"nome": "Residente 335", "data_nascimento": "1940-01-01"},
        ))
        assert residente.status_code == 201, residente.text
        residente_id = residente.json()["id"]
        for indice in range(101):
            criada = await client.post(
                "/api/intercorrencias/",
                headers=headers,
                json={"residente_id": residente_id, "tipo": f"queda {indice}", "categoria": "queda", "gravidade": "leve"},
            )
            assert criada.status_code == 201, criada.text
        listada = await client.get(
            "/api/intercorrencias/", headers=headers, params={"limit": LIMITE_MAXIMO}
        )
        assert listada.status_code == 200, listada.text
        assert len(listada.json()) == 100

    asyncio.run(_with_client(banco_335, cenario))
