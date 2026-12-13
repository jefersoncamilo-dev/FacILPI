"""#344 (Sprint 1, PR A): alergias estruturadas do residente.

1. ``/api/alergias``: registrar (tenant/autor da sessao, extras 422), listar,
   inativar com motivo (sem edicao nem exclusao), duplicidade e o estado
   "nega alergias conhecidas" (``nenhuma_conhecida``); auditoria.
2. Tenant e RBAC: 404 de outra ILPI igual ao de inexistente; 403 sem a chave
   ou em escopo global.
3. D6: ``residentes.alergias`` sai do contrato de escrita (ignorado no POST/PUT)
   e continua na leitura.
4. Migration 042: CHECKs, unico parcial, grants por perfil, downgrade recusa
   historico.
"""

import asyncio
import json
import os

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from .banco_modelo import migrar_de_modelo
from .test_alertas_gestor import _residente
from .test_d2_rotina import _headers, _new_id, _new_institution, _create_ilpi_user
from .test_d3_admissao import ALL, DOMAIN, _client, _setup
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.application.alergias import normalizar_substancia
from src.infrastructure import models as m
from .revisoes import ESQUEMA_DOS_MODELOS

ANTES = "041_estorno_intercorrencia"
HEAD = "042_alergias_residente"
URL = "/api/alergias/"
CLINICO = {"residentes:ler", "alergias:ler", "alergias:registrar", "alergias:inativar"}


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    # Schema que os modelos mapeiam (tests/revisoes.py): a 054 mudou `residentes`.
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _ilpi(db, nome="ILPI 344", permissions=CLINICO):
    ilpi = _new_institution(nome)
    user = await _create_ilpi_user(db, ilpi, permissions=permissions)
    residente = await _residente(db, ilpi.id, "Residente 344")
    await db.commit()
    return ilpi, user, residente, _headers(user, ilpi_id=ilpi.id)


async def _trilha(db, acao, registro_id):
    return (await db.scalars(select(m.Auditoria).where(
        m.Auditoria.acao == acao, m.Auditoria.registro_id == registro_id))).all()


async def _registrar(client, h, residente_id, status=201, **extra):
    corpo = {"residente_id": residente_id, "tipo": "medicamento", "substancia": "Dipirona", "gravidade": "grave"}
    corpo.update(extra)
    r = await client.post(URL, headers=h, json=corpo)
    assert r.status_code == status, r.text
    return r.json()


def test_normalizar_substancia():
    assert normalizar_substancia("  Dipirona   Sódica ") == "dipirona sodica"
    assert normalizar_substancia("PENICILINA") == normalizar_substancia("penicilina")
    assert normalizar_substancia("Ácido Acetilsalicílico") == "acido acetilsalicilico"
    assert normalizar_substancia(None) == "" and normalizar_substancia("") == ""


# ---- 1. Registrar, listar, inativar ----

def test_registrar_listar_inativar(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        # Tenant e autor nunca vem do payload: extras sao recusados.
        for extra in ({"ilpi_id": _new_id()}, {"autor_id": _new_id()}, {"inativada_em": "2026-01-01T00:00:00Z"}):
            await _registrar(client, h, res.id, status=422, **extra)
        # Conteudo incompleto: 422.
        for corpo in ({"substancia": None}, {"substancia": "   "}, {"gravidade": None}, {"gravidade": "fatal"},
                      {"tipo": "planta"}):
            await _registrar(client, h, res.id, status=422, **corpo)

        a = await _registrar(client, h, res.id, substancia="  Dipirona Sódica ", reacao="Urticaria")
        assert a["substancia"] == "Dipirona Sódica" and a["gravidade"] == "grave" and a["ativa"] is True
        assert a["autor_id"] == user.id and a["residente_id"] == res.id and a["inativada_em"] is None
        linha = await db.scalar(select(m.AlergiaResidente).where(m.AlergiaResidente.id == a["id"]))
        assert linha.ilpi_id == ilpi.id
        [trilha] = await _trilha(db, "alergias.registrar", a["id"])
        assert trilha.usuario_id == user.id and trilha.ilpi_id == ilpi.id and trilha.entidade == "alergias_residente"
        assert json.loads(trilha.valores_posteriores)["substancia"] == "Dipirona Sódica"

        # Mesma substancia ativa (normalizada): 409. Outra substancia: ok.
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "tipo": "medicamento",
                                                    "substancia": "dipirona sodica", "gravidade": "leve"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "ALERGIA_CONFLITO"
        assert r.json()["detail"]["message"] == "Esta alergia já está registrada e ativa para este residente"
        b = await _registrar(client, h, res.id, tipo="alimento", substancia="Camarão", gravidade="desconhecida")

        r = await client.get(URL, headers=h, params={"residente_id": res.id})
        assert r.status_code == 200 and {x["id"] for x in r.json()} == {a["id"], b["id"]}

        # Inativar: motivo obrigatorio; conteudo intacto; segunda vez 409.
        url = f"/api/alergias/{a['id']}/inativar"
        for corpo in ({}, {"motivo": ""}, {"motivo": "  "}, {"motivo": "x", "inativada_por": _new_id()}):
            assert (await client.post(url, headers=h, json=corpo)).status_code == 422, corpo
        r = await client.post(url, headers=h, json={"motivo": "  Registrada no residente errado "})
        assert r.status_code == 200, r.text
        inativa = r.json()
        assert inativa["ativa"] is False and inativa["inativada_por"] == user.id
        assert inativa["motivo_inativacao"] == "Registrada no residente errado"
        assert inativa["substancia"] == "Dipirona Sódica" and inativa["gravidade"] == "grave"
        [trilha] = await _trilha(db, "alergias.inativar", a["id"])
        assert json.loads(trilha.valores_anteriores)["inativada_em"] is None
        assert json.loads(trilha.valores_posteriores)["motivo_inativacao"] == "Registrada no residente errado"
        r = await client.post(url, headers=h, json={"motivo": "de novo"})
        assert r.status_code == 409

        # Lista padrao so ativas; historico com incluir_inativas.
        r = await client.get(URL, headers=h, params={"residente_id": res.id})
        assert [x["id"] for x in r.json()] == [b["id"]]
        r = await client.get(URL, headers=h, params={"residente_id": res.id, "incluir_inativas": True})
        assert {x["id"] for x in r.json()} == {a["id"], b["id"]}
        # Corrigir = registrar de novo.
        await _registrar(client, h, res.id, substancia="Dipirona", gravidade="moderada")

        # Sem edicao nem exclusao pela API: nao ha rota (404/405) e a linha fica intacta.
        assert (await client.put(f"/api/alergias/{b['id']}", headers=h, json={"gravidade": "leve"})).status_code in (404, 405)
        assert (await client.patch(f"/api/alergias/{b['id']}", headers=h, json={"gravidade": "leve"})).status_code in (404, 405)
        assert (await client.delete(f"/api/alergias/{b['id']}", headers=h)).status_code in (404, 405)
        assert (await db.scalar(select(m.AlergiaResidente.gravidade).where(m.AlergiaResidente.id == b["id"]))) == "desconhecida"
        # Lista da ILPI (sem residente_id) traz as ativas de todos.
        r = await client.get(URL, headers=h)
        assert r.status_code == 200 and len(r.json()) == 2
    asyncio.run(_client(api_db, op))


def test_nega_alergias_conhecidas(api_db):
    async def op(client, db):
        _, _, res, h = await _ilpi(db)
        for extra in ({"substancia": "Dipirona", "gravidade": None}, {"substancia": None, "gravidade": "leve"},
                      {"substancia": None, "gravidade": None, "reacao": "x"}):
            await _registrar(client, h, res.id, status=422, tipo="nenhuma_conhecida", **extra)
        nega = await _registrar(client, h, res.id, tipo="nenhuma_conhecida", substancia=None, gravidade=None)
        assert nega["tipo"] == "nenhuma_conhecida" and nega["substancia"] is None and nega["ativa"]
        # Repetido ou alergia por cima do "nega": 409 (a pessoa inativa antes, com motivo).
        await _registrar(client, h, res.id, status=409, tipo="nenhuma_conhecida", substancia=None, gravidade=None)
        await _registrar(client, h, res.id, status=409)
        r = await client.post(f"/api/alergias/{nega['id']}/inativar", headers=h, json={"motivo": "Familia informou alergia"})
        assert r.status_code == 200, r.text
        await _registrar(client, h, res.id)
        # Com alergia ativa nao se registra "nega".
        await _registrar(client, h, res.id, status=409, tipo="nenhuma_conhecida", substancia=None, gravidade=None)
    asyncio.run(_client(api_db, op))


# ---- 2. Tenant e RBAC ----

def test_tenant_e_permissoes(api_db):
    async def op(client, db):
        ilpi, _, res, h = await _ilpi(db)
        a = await _registrar(client, h, res.id)
        _, _, res_outra, h_outra = await _ilpi(db, "ILPI vizinha")

        # Outra ILPI: o mesmo 404 de inexistente, para residente e para alergia.
        for rid in (res.id, _new_id()):
            r = await client.get(URL, headers=h_outra, params={"residente_id": rid})
            assert r.status_code == 404, r.text
            r = await client.post(URL, headers=h_outra, json={"residente_id": rid, "tipo": "outro",
                                                              "substancia": "Latex", "gravidade": "leve"})
            assert r.status_code == 404, r.text
        for aid in (a["id"], _new_id()):
            r = await client.post(f"/api/alergias/{aid}/inativar", headers=h_outra, json={"motivo": "x"})
            assert r.status_code == 404, r.text
        # A lista da ILPI vizinha nao enxerga a alergia daqui.
        assert (await client.get(URL, headers=h_outra)).json() == []
        assert (await db.scalar(select(m.AlergiaResidente.inativada_em).where(m.AlergiaResidente.id == a["id"]))) is None

        # So leitura (cuidador): le, nao registra nem inativa.
        leitor = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler", "alergias:ler"}, profile_key="so_ler")
        # Sem chave de alergia (administrativo): nem le.
        admin = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler", "residentes:atualizar"}, profile_key="adm")
        await db.commit()
        hl, ha = _headers(leitor, ilpi_id=ilpi.id), _headers(admin, ilpi_id=ilpi.id)
        assert (await client.get(URL, headers=hl, params={"residente_id": res.id})).status_code == 200
        await _registrar(client, hl, res.id, status=403, substancia="Latex")
        assert (await client.post(f"/api/alergias/{a['id']}/inativar", headers=hl, json={"motivo": "x"})).status_code == 403
        assert (await client.get(URL, headers=ha)).status_code == 403
        await _registrar(client, ha, res.id, status=403, substancia="Latex")
        # Escopo global nao toca dado clinico.
        _, user, _, _ = await _ilpi(db, "ILPI global")
        assert (await client.get(URL, headers=_headers(user, scope="global"))).status_code == 403
    asyncio.run(_client(api_db, op))


# ---- 3. Texto legado congelado ----

def test_texto_legado_fora_da_escrita(api_db):
    async def op(client, db):
        _, _, _, _, h = await _setup(db, permissions=ALL | DOMAIN | {"residentes:atualizar"})
        r = await client.post("/api/residentes/", headers=h, json={
            "nome": "Maria Legado", "data_nascimento": "1940-05-01", "alergias": "dipirona"})
        assert r.status_code == 201, r.text
        rid = r.json()["id"]
        assert r.json()["alergias"] is None
        # Texto anterior a #344 continua na leitura, mas o PUT nao o muda.
        await db.execute(text("UPDATE residentes SET alergias = 'penicilina (anotacao antiga)' WHERE id = :id"), {"id": rid})
        await db.commit()
        r = await client.put(f"/api/residentes/{rid}", headers=h, json={"alergias": "nenhuma", "restricoes": "sem sal"})
        assert r.status_code == 200, r.text
        assert r.json()["alergias"] == "penicilina (anotacao antiga)" and r.json()["restricoes"] == "sem sal"
        r = await client.get(f"/api/residentes/{rid}", headers=h)
        assert r.json()["alergias"] == "penicilina (anotacao antiga)"
    asyncio.run(_client(api_db, op))


# ---- 4. Migration 042 ----

async def _seed(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-344', 'ILPI 344')"))
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-345', 'ILPI 345')"))
    await connection.execute(text(
        "INSERT INTO residentes (id, instituicao_id, nome, data_nascimento, alergias) "
        "VALUES ('r-344', 'i-344', 'R', '1940-01-01', 'dipirona')"))
    await connection.execute(text(
        "INSERT INTO users (id, email, nome, password_hash, ativo) VALUES ('u-344', 'u344@example.test', 'U', 'x', TRUE)"))


def _insere(aid, *, ilpi="i-344", tipo="medicamento", substancia="'Dipirona'", gravidade="'grave'", extra=""):
    colunas = "id, ilpi_id, residente_id, tipo, substancia, gravidade, autor_id" + (", " + extra.split("=")[0] if extra else "")
    valores = f"'{aid}', '{ilpi}', 'r-344', '{tipo}', {substancia}, {gravidade}, 'u-344'" + (", " + extra.split("=", 1)[1] if extra else "")
    return text(f"INSERT INTO alergias_residente ({colunas}) VALUES ({valores})")


def test_042_constraints_e_grants(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)

    async def verify(connection):
        # Texto legado intacto, nao migrado.
        assert (await connection.execute(text("SELECT alergias FROM residentes WHERE id = 'r-344'"))).scalar_one() == "dipirona"
        assert (await connection.execute(text("SELECT count(*) FROM alergias_residente"))).scalar_one() == 0
        await connection.execute(_insere("a-1"))
        await connection.execute(_insere("a-2", tipo="nenhuma_conhecida", substancia="NULL", gravidade="NULL"))
        invalidos = (
            _insere("x-1", substancia="NULL"),                                  # sem substancia
            _insere("x-2", substancia="'  '"),                                  # substancia vazia
            _insere("x-3", gravidade="'fatal'"),                                # gravidade fora da lista
            _insere("x-4", tipo="planta"),                                      # tipo fora da lista
            _insere("x-5", tipo="nenhuma_conhecida", gravidade="NULL"),         # "nega" com substancia
            _insere("x-6", tipo="nenhuma_conhecida", substancia="NULL", gravidade="NULL"),  # segundo "nega" ativo
            _insere("x-7", ilpi="i-345"),                                       # residente de outra ILPI
            _insere("x-8", extra="inativada_em=CURRENT_TIMESTAMP"),             # inativacao incompleta
        )
        for sql in invalidos:
            with pytest.raises((IntegrityError, DBAPIError)):
                async with connection.begin_nested():
                    await connection.execute(sql)
        # Inativado o "nega", outro pode ser registrado.
        await connection.execute(text(
            "UPDATE alergias_residente SET inativada_em = CURRENT_TIMESTAMP, inativada_por = 'u-344', "
            "motivo_inativacao = 'erro' WHERE id = 'a-2'"))
        await connection.execute(_insere("a-3", tipo="nenhuma_conhecida", substancia="NULL", gravidade="NULL"))

        async def perfis(chave):
            return set((await connection.execute(text(
                "SELECT DISTINCT p.chave FROM perfil_permissoes pp JOIN perfis p ON p.id = pp.perfil_id "
                "JOIN permissoes pe ON pe.id = pp.permissao_id WHERE pe.chave = :c"), {"c": chave})).scalars().all())
        assert await perfis("alergias:ler") == {"cuidador", "enfermagem", "medico", "responsavel_tecnico", "ilpi_admin"}
        for chave in ("alergias:registrar", "alergias:inativar"):
            assert await perfis(chave) == {"enfermagem", "medico", "responsavel_tecnico"}
    asyncio.run(_connection(migration_db, verify))


def test_042_downgrade_recusa_historico_e_reaplica(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)
    _migrate(migration_db, ANTES, "downgrade")

    async def sem_tabela(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert (await connection.execute(text(
            "SELECT count(*) FROM permissoes WHERE modulo = 'alergias'"))).scalar_one() == 0
    asyncio.run(_connection(migration_db, sem_tabela))

    _migrate(migration_db, HEAD)

    async def registrar(connection):
        await connection.execute(_insere("a-1"))
    asyncio.run(_connection(migration_db, registrar))
    _migrate(migration_db, ANTES, "downgrade", success=False)
