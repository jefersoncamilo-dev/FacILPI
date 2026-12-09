"""#339 (PR A): avaliacao e sinal vital nao sao sobrescritos; corrigem por estorno.

1. ``POST /avaliacoes/{id}/estornar`` e ``POST /sinais-vitais/{id}/estornar``:
   motivo obrigatorio, autor/tenant/residente da sessao e do original, original
   intacto, substituto opcional, auditoria; 403 sem permissao, 404 de outra ILPI,
   409 no segundo estorno. ``PUT /avaliacoes/{id}`` responde 410.
2. Leitores: alerta de avaliacao vencida, prontuario, grau e PAIS (D5).
3. Migration 040: colunas, CHECK, substituto unico, chaves so para Enfermagem e
   RT, downgrade recusa historico de estorno.
"""

import asyncio
import json
import os
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from .banco_modelo import migrar_de_modelo
from .revisoes import ESQUEMA_DOS_MODELOS
from .test_alertas_gestor import _agora, _alertas, _gestor, _hoje, _por_regra, _residente, _um
from .test_d2_rotina import _headers, _new_id, _new_institution, _create_ilpi_user
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.infrastructure import models as m

ANTES = "039_auditoria_append_only"
HEAD = "040_estorno_avaliacao_sinal"
CHAVES = ("avaliacoes:corrigir", "sinais_vitais:corrigir")
CLINICO = {
    "residentes:ler", "avaliacoes:ler", "avaliacoes:criar", "avaliacoes:atualizar", "avaliacoes:corrigir",
    "sinais_vitais:ler", "sinais_vitais:criar", "sinais_vitais:corrigir",
}


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    # A API usa os modelos atuais (a 044 acrescentou colunas em avaliacoes).
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _ilpi(db, nome="ILPI 339", permissions=CLINICO):
    ilpi = _new_institution(nome)
    user = await _create_ilpi_user(db, ilpi, permissions=permissions)
    residente = await _residente(db, ilpi.id, "Residente 339")
    await db.commit()
    return ilpi, user, residente, _headers(user, ilpi_id=ilpi.id)


async def _trilha(db, acao, registro_id):
    return (await db.scalars(select(m.Auditoria).where(
        m.Auditoria.acao == acao, m.Auditoria.registro_id == registro_id))).all()


# ---- 1. Rotas ----

def test_avaliacao_estorno_com_substituto(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        r = await client.post("/api/avaliacoes/", headers=h, json={
            "residente_id": res.id, "tipo": "Katz", "pontuacao": 3, "classificacao": "Dependente parcial",
            "data": "2026-11-20T10:00:00Z"})
        assert r.status_code == 201, r.text
        original = r.json()

        outro = await _ilpi(db, "ILPI vizinha")
        r = await client.post(f"/api/avaliacoes/{original['id']}/estornar", headers=h, json={
            "motivo": "  Pontuacao digitada errada  ",
            "substituto": {"tipo": "Katz", "pontuacao": 5, "classificacao": "Independente",
                           "residente_id": outro[2].id, "ilpi_id": outro[0].id, "autor_id": outro[1].id}})
        assert r.status_code == 200, r.text
        corpo = r.json()
        est, sub = corpo["estornado"], corpo["substituto"]
        # Original intacto: so ganha a marca do estorno.
        assert est["id"] == original["id"] and est["pontuacao"] == 3 and est["classificacao"] == "Dependente parcial"
        assert est["motivo_estorno"] == "Pontuacao digitada errada"
        assert est["estornado_por"] == user.id and est["estornado_em"] is not None
        # Substituto: registro novo, residente do original, tenant e autor da sessao.
        assert sub["id"] != original["id"] and sub["substitui_id"] == original["id"]
        assert sub["residente_id"] == res.id and sub["autor_id"] == user.id and sub["pontuacao"] == 5
        assert sub["data"].startswith("2026-11-20T10:00")
        linha = await db.scalar(select(m.Avaliacao).where(m.Avaliacao.id == sub["id"]))
        assert linha.ilpi_id == ilpi.id

        [estorno] = await _trilha(db, "avaliacoes.estornar", original["id"])
        assert estorno.usuario_id == user.id and estorno.ilpi_id == ilpi.id
        assert json.loads(estorno.valores_posteriores)["motivo_estorno"] == "Pontuacao digitada errada"
        assert len(await _trilha(db, "avaliacoes.criar", sub["id"])) == 1

        # Segundo estorno do mesmo registro: 409, nada muda.
        r = await client.post(f"/api/avaliacoes/{original['id']}/estornar", headers=h, json={"motivo": "De novo"})
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "REGISTRO_JA_ESTORNADO"

        # PUT nao sobrescreve mais.
        r = await client.put(f"/api/avaliacoes/{sub['id']}", headers=h, json={"pontuacao": 1})
        assert r.status_code == 410, r.text
        assert (await db.scalar(select(m.Avaliacao.pontuacao).where(m.Avaliacao.id == sub["id"]))) == 5
    asyncio.run(_client(api_db, op))


def test_estorno_recusas(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        av = (await client.post("/api/avaliacoes/", headers=h, json={"residente_id": res.id, "tipo": "Lawton"})).json()
        sv = (await client.post("/api/sinais-vitais/", headers=h, json={"residente_id": res.id, "peso": 61.5})).json()

        for url in (f"/api/avaliacoes/{av['id']}/estornar", f"/api/sinais-vitais/{sv['id']}/estornar"):
            for corpo in ({}, {"motivo": ""}, {"motivo": "   "}):
                r = await client.post(url, headers=h, json=corpo)
                assert r.status_code == 422, (url, corpo, r.text)

        # Sem a chave de correcao (cuidador, ilpi_admin): 403.
        sem = await _create_ilpi_user(db, ilpi, permissions=CLINICO - set(CHAVES), profile_key="sem_correcao")
        await db.commit()
        hs = _headers(sem, ilpi_id=ilpi.id)
        assert (await client.post(f"/api/avaliacoes/{av['id']}/estornar", headers=hs, json={"motivo": "x"})).status_code == 403
        assert (await client.post(f"/api/sinais-vitais/{sv['id']}/estornar", headers=hs, json={"motivo": "x"})).status_code == 403
        # Escopo global (Platform Superuser) nao estorna registro clinico.
        r = await client.post(f"/api/avaliacoes/{av['id']}/estornar", headers=_headers(user, scope="global"), json={"motivo": "x"})
        assert r.status_code == 403

        # Outra ILPI: mesmo 404 de id inexistente, sem revelar existencia.
        _, _, _, h_outra = await _ilpi(db, "ILPI outra")
        for url in (f"/api/avaliacoes/{av['id']}/estornar", f"/api/sinais-vitais/{sv['id']}/estornar",
                    f"/api/avaliacoes/{_new_id()}/estornar"):
            r = await client.post(url, headers=h_outra, json={"motivo": "x"})
            assert r.status_code == 404, r.text
            assert r.json()["detail"]["code"] == "RESOURCE_NOT_FOUND"

        # Nenhuma recusa marcou estorno nem gravou trilha.
        for model, rid in ((m.Avaliacao, av["id"]), (m.SinalVital, sv["id"])):
            assert (await db.scalar(select(model.estornado_em).where(model.id == rid))) is None
        assert await _trilha(db, "avaliacoes.estornar", av["id"]) == []
        assert await _trilha(db, "sinais_vitais.estornar", sv["id"]) == []
    asyncio.run(_client(api_db, op))


def test_sinal_vital_estorno_e_prontuario(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, permissions=CLINICO)
        sv = (await client.post("/api/sinais-vitais/", headers=h, json={
            "residente_id": res.id, "temperatura": 38.9, "data": "2026-11-30T08:00:00Z"})).json()
        isolado = (await client.post("/api/sinais-vitais/", headers=h, json={
            "residente_id": res.id, "peso": 70, "data": "2026-11-29T08:00:00Z"})).json()

        # Substituto precisa de pelo menos um sinal.
        r = await client.post(f"/api/sinais-vitais/{sv['id']}/estornar", headers=h,
                              json={"motivo": "Termometro errado", "substituto": {"observacao": "so texto"}})
        assert r.status_code == 422, r.text
        r = await client.post(f"/api/sinais-vitais/{sv['id']}/estornar", headers=h,
                              json={"motivo": "Termometro errado", "substituto": {"temperatura": 36.9}})
        assert r.status_code == 200, r.text
        sub = r.json()["substituto"]
        assert sub["substitui_id"] == sv["id"] and sub["temperatura"] == 36.9 and sub["autor_id"] == user.id
        r = await client.post(f"/api/sinais-vitais/{isolado['id']}/estornar", headers=h, json={"motivo": "Paciente errado"})
        assert r.status_code == 200 and r.json()["substituto"] is None

        r = await client.get(f"/api/residentes/{res.id}/prontuario", headers=h, params={"origem": "sinal_vital"})
        assert r.status_code == 200, r.text
        eventos = {e["registro_id"]: e for e in r.json()["items"]}
        assert eventos[sv["id"]]["estornado"] and eventos[sv["id"]]["substituido_por"] == sub["id"]
        assert eventos[sv["id"]]["motivo_estorno"] == "Termometro errado"
        assert eventos[sub["id"]]["substituto"] and eventos[sub["id"]]["substitui_id"] == sv["id"]
        assert not eventos[sub["id"]]["estornado"]
        assert eventos[isolado["id"]]["estornado"] and not eventos[isolado["id"]]["substituido"]
    asyncio.run(_client(api_db, op))


# ---- 2. Leitores ----

def test_avaliacao_estornada_nao_cumpre_validade_nem_vira_evidencia(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI alerta 339", permissions={
            "alertas:ler", "avaliacoes:ler", "avaliacoes:criar", "avaliacoes:corrigir",
            "grau_dependencia:ler", "grau_dependencia:criar", "residentes:ler"})
        res = await _residente(db, ilpi.id, "Dirce Sintetica")
        vencida = m.Avaliacao(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, tipo="Katz", instrumento="Katz",
                              data=_agora() - timedelta(days=200), validade=_hoje() - timedelta(days=5))
        vigente = m.Avaliacao(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, tipo="Katz", instrumento="Katz",
                              classificacao="Grau II", data=_agora(), validade=_hoje() + timedelta(days=180))
        db.add_all([vencida, vigente])
        await db.commit()
        assert not _por_regra(await _alertas(client, h), "avaliacao_vencida")

        r = await client.post(f"/api/avaliacoes/{vigente.id}/estornar", headers=h, json={"motivo": "Residente errado"})
        assert r.status_code == 200, r.text
        # A vigente foi estornada: a vencida volta a cobrar.
        _um(await _alertas(client, h), "avaliacao_vencida", vencida.id)

        # D5: avaliacao estornada nao origina grau novo.
        r = await client.post("/api/graus-dependencia/", headers=h, json={
            "residente_id": res.id, "classificacao": "Grau II", "origem": "avaliacao", "avaliacao_id": vigente.id,
            "justificativa": "Confirmado"})
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["code"] == "REGISTRO_JA_ESTORNADO"
    asyncio.run(_client(api_db, op))


# ---- 3. Migration 040 ----

async def _seed(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-339', 'ILPI 339')"))
    await connection.execute(text(
        "INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) VALUES ('r-339', 'i-339', 'R', '1940-01-01')"))
    await connection.execute(text(
        "INSERT INTO users (id, email, nome, password_hash, ativo) VALUES ('u-339', 'u339@example.test', 'U', 'x', TRUE)"))
    await connection.execute(text(
        "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, pontuacao) VALUES ('a-339', 'r-339', 'i-339', 'Katz', 3)"))
    await connection.execute(text(
        "INSERT INTO sinais_vitais (id, residente_id, ilpi_id, peso) VALUES ('s-339', 'r-339', 'i-339', 60)"))


def test_040_constraints_e_grants(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)

    async def verify(connection):
        # Dados anteriores intactos e nao estornados.
        assert (await connection.execute(text("SELECT pontuacao, estornado_em FROM avaliacoes WHERE id = 'a-339'"))).one() == (3, None)
        for tabela, rid in (("avaliacoes", "a-339"), ("sinais_vitais", "s-339")):
            # Estorno incompleto ou sem motivo: CHECK recusa.
            for valores in ("estornado_em = CURRENT_TIMESTAMP",
                            "estornado_em = CURRENT_TIMESTAMP, estornado_por = 'u-339', motivo_estorno = '  '"):
                with pytest.raises((IntegrityError, DBAPIError)):
                    async with connection.begin_nested():
                        await connection.execute(text(f"UPDATE {tabela} SET {valores} WHERE id = '{rid}'"))
        # Substituto: mesmo residente e unico.
        await connection.execute(text(
            "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, substitui_id) VALUES ('a-340', 'r-339', 'i-339', 'Katz', 'a-339')"))
        with pytest.raises(IntegrityError):
            async with connection.begin_nested():
                await connection.execute(text(
                    "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, substitui_id) VALUES ('a-341', 'r-339', 'i-339', 'Katz', 'a-339')"))
        await connection.execute(text(
            "INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) VALUES ('r-340', 'i-339', 'R2', '1940-01-01')"))
        with pytest.raises(IntegrityError):
            async with connection.begin_nested():
                await connection.execute(text(
                    "INSERT INTO sinais_vitais (id, residente_id, ilpi_id, peso, substitui_id) VALUES ('s-340', 'r-340', 'i-339', 61, 's-339')"))
        # Chaves so em Enfermagem e RT (template e clones).
        perfis = (await connection.execute(text(
            "SELECT DISTINCT p.chave, pe.chave FROM perfil_permissoes pp JOIN perfis p ON p.id = pp.perfil_id "
            "JOIN permissoes pe ON pe.id = pp.permissao_id WHERE pe.chave IN ('avaliacoes:corrigir','sinais_vitais:corrigir')"))).all()
        assert {tuple(x) for x in perfis} == {(p, c) for p in ("enfermagem", "responsavel_tecnico") for c in CHAVES}
    asyncio.run(_connection(migration_db, verify))


def test_040_downgrade_recusa_estorno_e_reaplica(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)
    _migrate(migration_db, ANTES, "downgrade")

    async def sem_colunas(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert (await connection.execute(text(
            "SELECT count(*) FROM permissoes WHERE chave IN ('avaliacoes:corrigir','sinais_vitais:corrigir')"))).scalar_one() == 0
        assert (await connection.execute(text("SELECT pontuacao FROM avaliacoes WHERE id = 'a-339'"))).scalar_one() == 3
    asyncio.run(_connection(migration_db, sem_colunas))

    _migrate(migration_db, HEAD)

    async def estornar(connection):
        await connection.execute(text(
            "UPDATE sinais_vitais SET estornado_em = CURRENT_TIMESTAMP, estornado_por = 'u-339', motivo_estorno = 'erro' WHERE id = 's-339'"))
    asyncio.run(_connection(migration_db, estornar))
    _migrate(migration_db, ANTES, "downgrade", success=False)


def test_ids_de_revisao_cabem_no_alembic_version():
    # alembic_version.version_num e VARCHAR(32) no PostgreSQL; o SQLite nao
    # impoe o limite, entao so o CI em PostgreSQL pegaria um id maior (#339).
    import pathlib
    import re
    pasta = pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions"
    longos = {
        rev: arquivo.name
        for arquivo in pasta.glob("*.py")
        for rev in re.findall(r'^revision: str = "([^"]+)"', arquivo.read_text(encoding="utf-8"), re.M)
        if len(rev) > 32
    }
    assert longos == {}
