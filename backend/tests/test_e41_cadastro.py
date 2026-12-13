"""Pós-QA E4.1 (D3) e identificação civil da E4.4: o cadastro grava RG, nome
social, foto e restrição alimentar (à parte das alergias), e quem lê o cadastro
(Nutrição, Enfermagem e Cuidador) vê a restrição."""
import asyncio

from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d4_prontuario import (  # noqa: F401
    _create_ilpi_user, _create_residente, _headers, _new_inst, _with_client, prontuario_db,
)

FOTO = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
CADASTRO = {
    "nome": "Joana Cadastro", "data_nascimento": "1941-03-02", "sexo": "F",
    "nome_social": "Jô", "rg": "12.345.678-9", "foto": FOTO,
    "restricao_alimentar": "Dieta hipossódica", "apelido": "Dona Jô", "estado_civil": "viuvo",
    "naturalidade": "Campinas/SP", "profissao": "Costureira", "cidade_origem": "Jundiaí",
}


def test_cadastro_grava_rg_nome_social_foto_restricao_e_identificacao_civil(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        adm = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler", "residentes:criar", "residentes:atualizar"})
        cuidador = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler"}, profile_key="cuidador")
        await db.commit()

        r = await client.post("/api/residentes/", json=CADASTRO, headers=_headers(adm, ilpi_id=ilpi.id))
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        for campo, valor in CADASTRO.items():
            assert r.json()[campo] == valor, campo

        # Quem só lê o cadastro (Cuidador, Nutrição, Enfermagem) vê a restrição alimentar.
        lido = await client.get(f"/api/residentes/{rid}", headers=_headers(cuidador, ilpi_id=ilpi.id))
        assert lido.status_code == 200, lido.text
        assert lido.json()["restricao_alimentar"] == "Dieta hipossódica"
        assert lido.json()["alergias"] is None  # a dieta não vira alergia

        r = await client.put(f"/api/residentes/{rid}", json={"restricao_alimentar": "Sem açúcar", "estado_civil": "casado"},
                             headers=_headers(adm, ilpi_id=ilpi.id))
        assert r.status_code == 200, r.text
        assert r.json()["restricao_alimentar"] == "Sem açúcar"
        assert r.json()["estado_civil"] == "casado"
        assert r.json()["rg"] == "12.345.678-9"
    asyncio.run(_with_client(prontuario_db, op))


def test_rg_e_campos_novos_sao_opcionais(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        adm = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler", "residentes:criar"})
        await db.commit()
        r = await client.post("/api/residentes/", json={"nome": "Sem RG", "data_nascimento": "1940-01-01"},
                              headers=_headers(adm, ilpi_id=ilpi.id))
        assert r.status_code == 201, r.text
        assert r.json()["rg"] is None and r.json()["restricao_alimentar"] is None and r.json()["foto"] is None
    asyncio.run(_with_client(prontuario_db, op))


def test_foto_e_estado_civil_invalidos_sao_recusados(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        adm = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler", "residentes:criar", "residentes:atualizar"})
        res = await _create_residente(db, ilpi.id)
        res.foto = "https://exemplo.invalido/legado.jpg"  # valor antigo segue legível
        await db.commit()
        h = _headers(adm, ilpi_id=ilpi.id)
        base = {"nome": "Foto Ruim", "data_nascimento": "1940-01-01"}
        for foto in ("javascript:alert(1)", "data:text/html;base64,PGgxPg==", "data:image/jpeg;base64," + "A" * 400_000):
            r = await client.post("/api/residentes/", json={**base, "foto": foto}, headers=h)
            assert r.status_code == 422, (foto[:30], r.text)
        r = await client.post("/api/residentes/", json={**base, "estado_civil": "enrolado"}, headers=h)
        assert r.status_code == 422, r.text
        r = await client.put(f"/api/residentes/{res.id}", json={"foto": "javascript:alert(1)"}, headers=h)
        assert r.status_code == 422, r.text
        lido = await client.get(f"/api/residentes/{res.id}", headers=h)
        assert lido.status_code == 200 and lido.json()["foto"] == "https://exemplo.invalido/legado.jpg"
    asyncio.run(_with_client(prontuario_db, op))


def test_054_upgrade_downgrade_sem_descartar_dado(migration_db):
    from sqlalchemy import text
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "054_residente_cadastro")

    async def com_dado(conn):
        await conn.execute(text("INSERT INTO instituicoes (id, razao_social, situacao) VALUES ('i054', 'ILPI 054', 'ATIVA')"))
        await conn.execute(text("INSERT INTO residentes (id, instituicao_id, nome, data_nascimento, restricao_alimentar) "
                                "VALUES ('r054', 'i054', 'Res 054', '1940-01-01', 'Hipossódica')"))
    asyncio.run(_connection(migration_db, com_dado))
    _migrate(migration_db, "053_meta_necessidade", command="downgrade", success=False)

    async def sem_dado(conn):
        await conn.execute(text("UPDATE residentes SET restricao_alimentar = NULL WHERE id = 'r054'"))
    asyncio.run(_connection(migration_db, sem_dado))
    _migrate(migration_db, "053_meta_necessidade", command="downgrade")
    _migrate(migration_db, "054_residente_cadastro")
