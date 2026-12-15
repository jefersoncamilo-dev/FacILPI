"""E3.6 (D42, D28; P18 pela recomendação padrão): listas no PAIS, meta ligada à
necessidade e catálogo sem medicamento repetido. Texto antigo não se perde."""
import asyncio

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from src.application import schemas as s
from src.infrastructure import models as m

from . import test_fase5a3b_sinais_vitais_rbac_tenant as h
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_c5_medicacao import MED, _post, _setup, c5_db, clock  # noqa: F401
from .test_c5_medicacao_migration import c5_migration_db  # noqa: F401
from .test_d2_rotina import (
    PAIS6, _create_funcionario, _create_ilpi_user, _create_residente, _headers, _headers_aprovador,
    _new_institution, _with_client, rotina_db,  # noqa: F401
)


def test_gravidade_e_prioridade_so_da_lista_aceitando_como_ja_vinham():
    assert s.NecessidadeCreate(descricao="Queda", gravidade="Alta").gravidade == "alta"
    assert s.IntervencaoCreate(descricao="Banho", prioridade="Média").prioridade == "media"
    assert s.IntervencaoPatch(prioridade=None).prioridade is None
    with pytest.raises(ValidationError) as erro:
        s.IntervencaoCreate(descricao="Banho", prioridade="urgentíssima")
    assert [e["msg"] for e in erro.value.errors()] == ["Escolha baixa, média ou alta."]


def test_meta_ligada_a_necessidade_do_mesmo_plano_e_copiada_na_nova_versao(rotina_db):
    async def op(client, db):
        ilpi = _new_institution()
        user = await _create_ilpi_user(db, ilpi, permissions=PAIS6)
        rev = await _create_funcionario(db, ilpi)
        res = await _create_residente(db, ilpi.id)
        outro = await _create_residente(db, ilpi.id, nome="Outra")
        await db.commit()
        hd = _headers(user, ilpi_id=ilpi.id)

        async def plano(residente_id):
            r = await client.post("/api/planos-cuidados/", json={"residente_id": residente_id, "data_inicial": "2026-01-01"}, headers=hd)
            assert r.status_code == 201, r.text
            pid = r.json()["id"]
            assert (await client.patch(f"/api/planos-cuidados/{pid}", json={"situacao": "em_elaboracao"}, headers=hd)).status_code == 200
            return pid
        pid, pid2 = await plano(res.id), await plano(outro.id)
        nec = (await client.post(f"/api/planos-cuidados/{pid}/necessidades", json={"descricao": "Risco de queda", "gravidade": "alta"}, headers=hd)).json()
        nec2 = (await client.post(f"/api/planos-cuidados/{pid2}/necessidades", json={"descricao": "Outra"}, headers=hd)).json()

        r = await client.post(f"/api/planos-cuidados/{pid}/metas", json={"descricao": "Zero quedas", "necessidade_id": nec["id"]}, headers=hd)
        assert r.status_code == 201 and r.json()["necessidade_id"] == nec["id"], r.text
        assert (await client.post(f"/api/planos-cuidados/{pid}/intervencoes", json={"descricao": "Grade", "prioridade": "Alta"}, headers=hd)).status_code == 201
        # Necessidade de outro plano: não existe para esta meta.
        r = await client.post(f"/api/planos-cuidados/{pid}/metas", json={"descricao": "X", "necessidade_id": nec2["id"]}, headers=hd)
        assert r.status_code == 404, r.text

        # Texto antigo (anterior à lista) continua gravado e legível.
        await db.execute(m.PaisNecessidade.__table__.update().where(m.PaisNecessidade.id == nec["id"]).values(gravidade="grave, cuidar à noite"))
        await db.commit()
        corpo = (await client.get(f"/api/planos-cuidados/{pid}", headers=hd)).json()
        assert corpo["necessidades"][0]["gravidade"] == "grave, cuidar à noite"

        # Ciclo até vigente e nova versão: a meta aponta para a necessidade copiada.
        assert (await client.post(f"/api/planos-cuidados/{pid}/revisar", json={"funcionario_id": rev.id}, headers=hd)).status_code == 200
        ha = await _headers_aprovador(db, ilpi.id, user)
        assert (await client.post(f"/api/planos-cuidados/{pid}/aprovar", headers=ha)).status_code == 200
        assert (await client.post(f"/api/planos-cuidados/{pid}/ativar", headers=hd)).status_code == 200
        r = await client.post(f"/api/planos-cuidados/{pid}/nova-versao", json={"motivo": "Revisão"}, headers=hd)
        assert r.status_code in (200, 201), r.text
        v2 = (await client.get(f"/api/planos-cuidados/{r.json()['id']}", headers=hd)).json()
        assert v2["necessidades"][0]["id"] != nec["id"]
        assert v2["metas"][0]["necessidade_id"] == v2["necessidades"][0]["id"]
        assert v2["necessidades"][0]["gravidade"] == "grave, cuidar à noite"
    asyncio.run(_with_client(rotina_db, op))


def test_catalogo_recusa_mesmo_nome_e_concentracao(c5_db, clock):
    async def scenario(client, db):
        _, _, _, headers = await _setup(db)
        await _post(client, MED, headers, {"nome": "Metformina", "concentracao": "500 mg"})
        for repetido in ({"nome": "Metformina", "concentracao": "500mg"}, {"nome": "METFORMINA 500 MG"}):
            r = await client.post(MED, headers=headers, json=repetido)
            assert r.status_code == 409 and r.json()["detail"]["code"] == "MEDICAMENTO_DUPLICADO", r.text
            assert "já está no catálogo" in r.json()["detail"]["message"]
        assert (await client.post(MED, headers=headers, json={"nome": "Metformina", "concentracao": "850 mg"})).status_code == 201
        total = len((await db.scalars(select(h.m.Medicamento))).all())
        assert total == 2
    asyncio.run(h._with_client(c5_db, scenario))


def test_053_upgrade_downgrade(migration_db):
    from .test_d3_admissao_migration import _migrate
    _migrate(migration_db, "053_meta_necessidade")
    _migrate(migration_db, "052_residente_medicos", command="downgrade")
    _migrate(migration_db, "053_meta_necessidade")
