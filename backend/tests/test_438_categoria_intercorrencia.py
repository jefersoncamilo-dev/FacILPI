"""#438 (Fase B, Sprint 4, S4.1): categoria enumerada da intercorrência.

Aceite (D1, D2):
- `categoria` obrigatória na criação e no substituto do estorno; fora da lista é 422;
- volta na leitura e entra nos valores auditados;
- filtro opcional `categoria` em GET /intercorrencias, no tenant da sessão;
- o legado fica `outra` (default da 067), sem heurística de texto;
- o banco recusa categoria fora da lista (CHECK);
- migration sobe, desce e sobe; o downgrade recusa se houver categoria classificada.
"""

import asyncio
import json

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from src.infrastructure import models as m
from . import test_fase5a3b_sinais_vitais_rbac_tenant as h
from .test_c5_medicacao import _post, _setup, c5_db, c5_head_db  # noqa: F401
from .test_c5_medicacao_migration import _migrate, c5_migration_db  # noqa: F401

BASE = "/api/intercorrencias/"
KEYS = {"intercorrencias:ler", "intercorrencias:criar", "intercorrencias:corrigir"}
CATEGORIAS = ["queda", "lesao_pressao", "infeccao", "broncoaspiracao", "evasao", "outra"]


def _corpo(residente_id, **campos):
    return {"residente_id": residente_id, "tipo": "Escorregou no banheiro", "categoria": "queda",
            "gravidade": "leve", **campos}


@pytest.mark.parametrize("categoria", CATEGORIAS)
def test_cria_e_le_cada_categoria(c5_db, categoria):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        criada = await _post(client, BASE, headers, _corpo(resident.id, categoria=categoria))
        assert criada["categoria"] == categoria
        lida = await client.get(BASE + criada["id"], headers=headers)
        assert lida.json()["categoria"] == categoria
    asyncio.run(h._with_client(c5_db, scenario))


@pytest.mark.parametrize("campos", [{"categoria": None}, {"categoria": "Queda"}, {"categoria": "quedas"},
                                    {"categoria": ""}, {"categoria": "lesao"}])
def test_categoria_obrigatoria_e_da_lista(c5_db, campos):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        r = await client.post(BASE, headers=headers, json=_corpo(resident.id, **campos))
        assert r.status_code == 422, r.text
        corpo = _corpo(resident.id)
        corpo.pop("categoria")
        assert (await client.post(BASE, headers=headers, json=corpo)).status_code == 422
        assert (await db.scalar(select(m.Intercorrencia.id))) is None
    asyncio.run(h._with_client(c5_db, scenario))


def test_auditoria_guarda_a_categoria(c5_db):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        criada = await _post(client, BASE, headers, _corpo(resident.id, categoria="broncoaspiracao"))
        valores = await db.scalar(select(m.Auditoria.valores_posteriores).where(
            m.Auditoria.acao == "intercorrencias.criar", m.Auditoria.registro_id == criada["id"]))
        assert json.loads(valores)["categoria"] == "broncoaspiracao"
    asyncio.run(h._with_client(c5_db, scenario))


def test_substituto_exige_categoria_e_grava_a_escolhida(c5_db):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        original = await _post(client, BASE, headers, _corpo(resident.id))
        sem = {"tipo": "Lesao no calcanhar", "gravidade": "moderada"}
        r = await client.post(BASE + original["id"] + "/estornar", headers=headers,
                              json={"motivo": "Era lesao por pressao", "substituto": sem})
        assert r.status_code == 422, r.text
        atual = (await client.get(BASE + original["id"], headers=headers)).json()
        assert atual["estornado_em"] is None

        r = await client.post(BASE + original["id"] + "/estornar", headers=headers, json={
            "motivo": "Era lesao por pressao", "substituto": {**sem, "categoria": "lesao_pressao"}})
        assert r.status_code == 200, r.text
        assert r.json()["estornado"]["categoria"] == "queda"
        assert r.json()["substituto"]["categoria"] == "lesao_pressao"
    asyncio.run(h._with_client(c5_db, scenario))


def test_filtro_por_categoria_no_tenant(c5_db):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        queda = await _post(client, BASE, headers, _corpo(resident.id))
        await _post(client, BASE, headers, _corpo(resident.id, tipo="Febre", categoria="infeccao"))
        _, _, outro_residente, outra = await _setup(db, KEYS)
        await _post(client, BASE, outra, _corpo(outro_residente.id))

        r = await client.get(BASE, headers=headers, params={"categoria": "queda"})
        assert r.status_code == 200, r.text
        assert [i["id"] for i in r.json()] == [queda["id"]]
        r = await client.get(BASE, headers=headers, params={"categoria": "queda", "residente_id": resident.id})
        assert [i["id"] for i in r.json()] == [queda["id"]]
        assert len((await client.get(BASE, headers=headers)).json()) == 2
        assert (await client.get(BASE, headers=headers, params={"categoria": "evasao"})).json() == []
        assert (await client.get(BASE, headers=headers, params={"categoria": "Queda"})).status_code == 422
    asyncio.run(h._with_client(c5_db, scenario))


def test_banco_recusa_categoria_fora_da_lista(c5_db):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        criada = await _post(client, BASE, headers, _corpo(resident.id))
        for valor in ("Queda", "desconhecida"):
            with pytest.raises(IntegrityError):
                await db.execute(update(m.Intercorrencia).where(m.Intercorrencia.id == criada["id"]).values(categoria=valor))
                await db.commit()
            await db.rollback()
    asyncio.run(h._with_client(c5_db, scenario))


# ---- Migration 067 ----

def test_067_sobe_desce_e_sobe(c5_migration_db):
    _migrate(c5_migration_db, "upgrade", "067_categoria_intercorrencia")
    _migrate(c5_migration_db, "downgrade", "066_tipo_cuidado_detalhes")
    _migrate(c5_migration_db, "upgrade", "067_categoria_intercorrencia")


def test_067_legado_fica_outra(c5_head_db):
    """Registro que existia antes da 067 (aqui: descida e nova subida) volta como `outra`."""
    ids = {}

    async def criar(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        ids["a"] = (await _post(client, BASE, headers, _corpo(resident.id, tipo="Queda antiga", categoria="outra")))["id"]
    asyncio.run(h._with_client(c5_head_db, criar))
    _migrate(c5_head_db, "downgrade", "066_tipo_cuidado_detalhes")
    _migrate(c5_head_db, "upgrade", "067_categoria_intercorrencia")

    async def ler(client, db):
        valor = await db.scalar(select(m.Intercorrencia.categoria).where(m.Intercorrencia.id == ids["a"]))
        assert valor == "outra"
    asyncio.run(h._with_client(c5_head_db, ler))


def test_067_downgrade_recusa_com_categoria(c5_head_db):
    async def scenario(client, db):
        _, _, resident, headers = await _setup(db, KEYS)
        await _post(client, BASE, headers, _corpo(resident.id, categoria="evasao"))
    asyncio.run(h._with_client(c5_head_db, scenario))
    resultado = _migrate(c5_head_db, "downgrade", "066_tipo_cuidado_detalhes", success=False)
    assert "067 recusa downgrade" in resultado.stdout + resultado.stderr
