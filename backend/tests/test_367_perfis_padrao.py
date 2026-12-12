"""#367: perfis padrao em toda ILPI, Gestor/Administrador completo e edicao de todos os modulos.

1. Catalogo na 047: template e clones de `ilpi_admin` com toda chave concedivel
   (guarda de CI para chave nova); acrescimos R3; ninguem recebe `tarefas` nem
   `portal_familia:ler` alem do familiar.
2. Migration 047: backfill dos clones que faltam, sem sobrescrever clone
   personalizado; auditoria; downgrade e recusa com vinculo.
3. API: ILPI criada pela plataforma nasce com os 10 perfis; catalogo local com
   modulos assistenciais; perfil do sistema nao editavel; anti-escalada no PUT
   de permissoes e na atribuicao de perfil; matriz pelo clone.

Somente bancos descartaveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
import json
import os

import pytest
from sqlalchemy import select, text

from .banco_modelo import migrar_de_modelo
from .sessao_teste import abrir_sessao, token_de
from .test_d2_rotina import _create_ilpi_user, _headers, _new_id, _new_institution, _new_link, _new_user
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.application import fase3a
from src.application.security import permissao_concedivel_ilpi
from src.infrastructure import models as m

ANTES = "046_dimensionamento"
HEAD = "047_perfis_padrao"
PADRAO = set(fase3a.PERFIS_PADRAO_ILPI)


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), HEAD)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


def _run(ref, operation):
    asyncio.run(_client(ref, operation))


async def _chaves_do_perfil(db, perfil_id):
    return set((await db.scalars(select(m.Permissao.chave).join(
        m.PerfilPermissao, m.PerfilPermissao.permissao_id == m.Permissao.id).where(
            m.PerfilPermissao.perfil_id == perfil_id))).all())


async def _concediveis(db):
    return {p.chave for p in (await db.scalars(select(m.Permissao))).all()
            if permissao_concedivel_ilpi(p.chave, p.modulo)}


async def _perfil_local(db, ilpi_id, chave):
    return (await db.scalars(select(m.Perfil).where(m.Perfil.ilpi_id == ilpi_id, m.Perfil.chave == chave))).one()


async def _ilpi_com_padroes(db):
    ilpi = _new_institution("ILPI 367")
    db.add(ilpi)
    await db.flush()
    await fase3a.provisionar_perfis_padrao(db, ilpi.id, None, None)
    await db.flush()
    return ilpi


async def _usuario_no_perfil(db, ilpi, perfil, nome):
    user = _new_user(nome=nome)
    db.add(user)
    await db.flush()
    db.add_all([m.Funcionario(id=_new_id(), ilpi_id=ilpi.id, usuario_id=user.id, nome=nome, situacao="ativo"),
                _new_link(user.id, perfil.id, ilpi.id)])
    await db.flush()
    await abrir_sessao(db, user)
    return user


def _code(response):
    detail = response.json().get("detail")
    return detail.get("code") if isinstance(detail, dict) else None


# ------------------------------------------------------------------ catalogo ----

def test_ilpi_admin_tem_tudo_que_e_concedivel_template_e_clones(api_db):
    """Guarda de CI (R2): chave nova sem grant ao ilpi_admin quebra aqui."""
    async def operation(client, db):
        await _ilpi_com_padroes(db)
        await db.commit()
        concediveis = await _concediveis(db)
        admins = (await db.scalars(select(m.Perfil).where(m.Perfil.chave == "ilpi_admin"))).all()
        assert len(admins) >= 2  # template + clone
        for perfil in admins:
            faltam = concediveis - await _chaves_do_perfil(db, perfil.id)
            assert not faltam, f"ilpi_admin ({perfil.ilpi_id}) sem {sorted(faltam)}"
        assert {"prescricoes:criar", "administracoes:criar", "dimensionamento:gerenciar",
                "multidisciplinar.psicologia:registrar"} <= concediveis
    _run(api_db, operation)


def test_r3_acrescimos_e_exclusivas(api_db):
    async def operation(client, db):
        templates = {p.chave: p for p in (await db.scalars(select(m.Perfil).where(m.Perfil.ilpi_id.is_(None)))).all()}
        chaves = {k: await _chaves_do_perfil(db, p.id) for k, p in templates.items()}
        assert {"doses_previstas:ler", "avaliacoes:criar", "ausencias:criar"} <= chaves["enfermagem"]
        assert {"doses_previstas:ler", "administracoes:criar", "escala:gerenciar", "admissoes:concluir"} <= chaves["responsavel_tecnico"]
        assert {"financeiro:gerenciar", "admissoes:avancar", "quartos_leitos:criar", "agenda:gerenciar"} <= chaves["administrativo"]
        assert "admissoes:concluir" not in chaves["administrativo"]
        assert {"sinais_vitais:criar", "grau_dependencia:ler"} <= chaves["cuidador"]
        # Cuidador segue sem medicacao e estoque por padrao (administracao e da enfermagem).
        assert not {"prescricoes:ler", "administracoes:criar", "estoque:ler"} & chaves["cuidador"]
        assert {"alertas:ler", "planos_cuidados:ler", "avaliacoes:criar"} <= chaves["fisioterapeuta"]
        assert {"familiares:criar", "portal_familia:publicar"} <= chaves["assistente_social"]
        assert "alergias:ler" in chaves["nutricionista"]
        for chave, permissoes in chaves.items():
            if chave != "familiar_portal":
                assert "portal_familia:ler" not in permissoes, chave
            if chave != "ilpi_admin":
                assert not {c for c in permissoes if c.startswith("tarefas:")}, chave
        # Platform Superuser continua sem modulo clinico.
        assert not {c for c in chaves["platform_superuser"] if c.split(":")[0] in {"prescricoes", "residentes"}}
    _run(api_db, operation)


# ----------------------------------------------------------------- migration ----

async def _seed_046(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-367', 'ILPI 367')"))
    await connection.execute(text(
        "INSERT INTO perfis (id, ilpi_id, nome, chave, escopo, situacao) "
        "VALUES ('p-cuid-367', 'i-367', 'Cuidador da casa', 'cuidador', 'ilpi', 'ativo')"))
    await connection.execute(text(
        "INSERT INTO perfil_permissoes (perfil_id, permissao_id) "
        "SELECT 'p-cuid-367', id FROM permissoes WHERE chave = 'residentes:ler'"))


async def _chaves_sql(connection, perfil_id):
    return set((await connection.execute(text(
        "SELECT p.chave FROM perfil_permissoes pp JOIN permissoes p ON p.id = pp.permissao_id "
        "WHERE pp.perfil_id = :p"), {"p": perfil_id})).scalars().all())


def test_047_backfill_preserva_personalizacao_audita_e_reverte(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed_046))
    _migrate(migration_db, HEAD)

    async def depois(connection):
        chaves = set((await connection.execute(text(
            "SELECT chave FROM perfis WHERE ilpi_id = 'i-367'"))).scalars().all())
        assert chaves == PADRAO
        # Clone personalizado: nao e reescrito; so ganha os acrescimos R3.
        assert await _chaves_sql(connection, "p-cuid-367") == {"residentes:ler", "grau_dependencia:ler",
                                                               "sinais_vitais:criar"}
        nome = (await connection.execute(text("SELECT nome FROM perfis WHERE id = 'p-cuid-367'"))).scalar_one()
        assert nome == "Cuidador da casa"
        # Clone novo = template atualizado.
        enf = (await connection.execute(text(
            "SELECT id FROM perfis WHERE ilpi_id = 'i-367' AND chave = 'enfermagem'"))).scalar_one()
        tpl = (await connection.execute(text(
            "SELECT id FROM perfis WHERE ilpi_id IS NULL AND chave = 'enfermagem'"))).scalar_one()
        assert await _chaves_sql(connection, enf) == await _chaves_sql(connection, tpl)
        auditoria = (await connection.execute(text(
            "SELECT valores_posteriores FROM auditoria WHERE acao = 'perfil.clonado' AND ilpi_id = 'i-367'"))).scalars().all()
        assert sorted(json.loads(v)["chave"] for v in auditoria) == sorted(PADRAO - {"cuidador"})
        assert all(json.loads(v)["origem"] == "047" for v in auditoria)
        assert (await connection.execute(text(
            "SELECT descricao FROM permissoes WHERE chave = 'agenda:ler'"))).scalar_one().startswith("Ver a agenda")
    asyncio.run(_connection(migration_db, depois))

    # Vinculo num clone criado pela 047: downgrade recusa.
    async def vincula(connection):
        await connection.execute(text(
            "INSERT INTO users (id, nome, email, password_hash, ativo) VALUES ('u-367', 'U', 'u367@example.com', 'x', true)"))
        await connection.execute(text(
            "INSERT INTO usuario_ilpi_perfis (id, usuario_id, ilpi_id, perfil_id, situacao) "
            "SELECT 'v-367', 'u-367', 'i-367', id, 'ativo' FROM perfis WHERE ilpi_id = 'i-367' AND chave = 'medico'"))
    asyncio.run(_connection(migration_db, vincula))
    resultado = _migrate(migration_db, ANTES, "downgrade", success=False)
    assert "047 recusa downgrade" in resultado.stdout + resultado.stderr

    async def desvincula(connection):
        await connection.execute(text("DELETE FROM usuario_ilpi_perfis WHERE id = 'v-367'"))
    asyncio.run(_connection(migration_db, desvincula))
    _migrate(migration_db, ANTES, "downgrade")

    async def voltou(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert set((await connection.execute(text(
            "SELECT chave FROM perfis WHERE ilpi_id = 'i-367'"))).scalars().all()) == {"cuidador"}
        assert await _chaves_sql(connection, "p-cuid-367") == {"residentes:ler"}
        admin = (await connection.execute(text(
            "SELECT id FROM perfis WHERE ilpi_id IS NULL AND chave = 'ilpi_admin'"))).scalar_one()
        assert "prescricoes:criar" not in await _chaves_sql(connection, admin)
        assert "dimensionamento:ler" in await _chaves_sql(connection, admin)
    asyncio.run(_connection(migration_db, voltou))
    _migrate(migration_db, HEAD)


# ----------------------------------------------------------------------- API ----

def test_ilpi_criada_pela_plataforma_nasce_com_os_perfis_padrao(api_db):
    async def operation(client, db):
        operador = _new_user(nome="Operador 367")
        db.add(operador)
        await db.flush()
        plataforma = (await db.scalars(select(m.Perfil).where(
            m.Perfil.chave == "platform_superuser", m.Perfil.ilpi_id.is_(None)))).one()
        db.add(m.UsuarioIlpiPerfil(id=_new_id(), usuario_id=operador.id, perfil_id=plataforma.id,
                                   ilpi_id=None, situacao="ativo"))
        await db.flush()
        await abrir_sessao(db, operador)
        await db.commit()
        r = await client.post("/api/platform/instituicoes", headers=_headers(operador, scope="global"),
                              json={"razao_social": "ILPI Nova 367", "capacidade": 20})
        assert r.status_code == 201, r.text
        ilpi_id = r.json()["id"]
        locais = set((await db.scalars(select(m.Perfil.chave).where(m.Perfil.ilpi_id == ilpi_id))).all())
        assert locais == PADRAO
        auditoria = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.ilpi_id == ilpi_id, m.Auditoria.acao == "perfil.clonado"))).all()
        assert len(auditoria) == len(PADRAO)
        assert {a.usuario_id for a in auditoria} == {operador.id}
    _run(api_db, operation)


def test_catalogo_local_e_flags_do_perfil(api_db):
    async def operation(client, db):
        ilpi = await _ilpi_com_padroes(db)
        gestor = await _usuario_no_perfil(db, ilpi, await _perfil_local(db, ilpi.id, "ilpi_admin"), "Gestora 367")
        await db.commit()
        h = _headers(gestor, ilpi_id=ilpi.id)
        catalogo = {p["chave"] for p in (await client.get("/api/permissoes/", headers=h)).json()}
        assert {"residentes:ler", "prescricoes:criar", "sinais_vitais:criar", "dimensionamento:gerenciar"} <= catalogo
        assert not {"portal_familia:ler", "tarefas:ler", "ilpis:criar"} & catalogo
        admin = await _perfil_local(db, ilpi.id, "ilpi_admin")
        enf = await _perfil_local(db, ilpi.id, "enfermagem")
        a = (await client.get(f"/api/perfis/{admin.id}/permissoes", headers=h)).json()
        assert a["perfil_sistema"] is True and a["editavel"] is False and a["perfil_padrao"] is True
        e = (await client.get(f"/api/perfis/{enf.id}/permissoes", headers=h)).json()
        assert e["perfil_sistema"] is False and e["editavel"] is True and e["perfil_padrao"] is True
    _run(api_db, operation)


def test_gestor_edita_modulo_assistencial_mas_nao_o_perfil_do_sistema(api_db):
    async def operation(client, db):
        ilpi = await _ilpi_com_padroes(db)
        admin = await _perfil_local(db, ilpi.id, "ilpi_admin")
        gestor = await _usuario_no_perfil(db, ilpi, admin, "Gestora 367")
        cuidador = await _perfil_local(db, ilpi.id, "cuidador")
        await db.commit()
        h = _headers(gestor, ilpi_id=ilpi.id)
        novas = sorted(await _chaves_do_perfil(db, cuidador.id) | {"prescricoes:ler", "administracoes:criar"})
        r = await client.put(f"/api/perfis/{cuidador.id}/permissoes", headers=h, json={"permissoes": novas})
        assert r.status_code == 200, r.text
        await db.refresh(cuidador)
        assert {"prescricoes:ler", "administracoes:criar"} <= await _chaves_do_perfil(db, cuidador.id)
        r = await client.put(f"/api/perfis/{admin.id}/permissoes", headers=h, json={"permissoes": ["residentes:ler"]})
        assert r.status_code == 403 and _code(r) == "PERFIL_SISTEMA"
        for proibida in ("tarefas:ler", "portal_familia:ler"):
            r = await client.put(f"/api/perfis/{cuidador.id}/permissoes", headers=h,
                                 json={"permissoes": novas + [proibida]})
            assert r.status_code == 403 and _code(r) == "PERMISSAO_FORBIDDEN", proibida
        # Matriz mostra o que o clone tem, nao o template.
        matriz = {p["chave"]: p for p in (await client.get("/api/matriz/perfis", headers=h)).json()}
        assert "prescricoes:ler" in matriz["cuidador"]["permissoes"]
        # E2.4 (#379, P11): o Gestor volta a nao praticar ato clinico, entao o aviso
        # da #15 ("registro clinico bloqueado") vale de novo para ele.
        r = await client.get("/api/transicao-clinica/", headers=h)
        assert r.status_code == 200 and r.json()["afeta_esta_sessao"] is True, r.text
    _run(api_db, operation)


def test_anti_escalada_no_put_e_na_atribuicao(api_db):
    async def operation(client, db):
        ilpi = await _ilpi_com_padroes(db)
        chefe = await _create_ilpi_user(
            db, ilpi, profile_key="chefe_367",
            permissions={"perfis:ler", "perfis:atribuir_permissao", "usuarios:atribuir_perfil", "usuarios:ler",
                         "residentes:ler", "sinais_vitais:ler", "sinais_vitais:criar"})
        alvo = await _usuario_no_perfil(db, ilpi, await _perfil_local(db, ilpi.id, "cuidador"), "Alvo 367")
        cuidador = await _perfil_local(db, ilpi.id, "cuidador")
        enfermagem = await _perfil_local(db, ilpi.id, "enfermagem")
        await db.commit()
        h = _headers(chefe, ilpi_id=ilpi.id)
        atuais = await _chaves_do_perfil(db, cuidador.id)
        # (administracoes:criar: chave que o chefe nao tem e que a matriz nao veda ao cuidador.)
        r = await client.put(f"/api/perfis/{cuidador.id}/permissoes", headers=h,
                             json={"permissoes": sorted(atuais | {"administracoes:criar"})})
        assert r.status_code == 403 and _code(r) == "PERMISSAO_ESCALATION"
        # O que ele possui ele concede; o que o perfil ja tinha (e ele nao) nao conta como concessao.
        r = await client.put(f"/api/perfis/{cuidador.id}/permissoes", headers=h,
                             json={"permissoes": sorted((atuais - {"grau_dependencia:ler"}) | {"sinais_vitais:ler"})})
        assert r.status_code == 200, r.text
        r = await client.post(f"/api/usuarios/{alvo.id}/perfis", headers=h, json={"perfil_id": enfermagem.id})
        assert r.status_code == 403 and _code(r) == "PERMISSAO_ESCALATION"
        vinculos = (await db.scalars(select(m.UsuarioIlpiPerfil).where(
            m.UsuarioIlpiPerfil.usuario_id == alvo.id, m.UsuarioIlpiPerfil.perfil_id == enfermagem.id))).all()
        assert vinculos == []
        # Gestor/Administrador da propria ILPI: excecao nomeada.
        gestor = await _usuario_no_perfil(db, ilpi, await _perfil_local(db, ilpi.id, "ilpi_admin"), "Gestora 367")
        await db.commit()
        r = await client.post(f"/api/usuarios/{alvo.id}/perfis", headers=_headers(gestor, ilpi_id=ilpi.id),
                              json={"perfil_id": enfermagem.id})
        assert r.status_code == 201, r.text
    _run(api_db, operation)


def test_perfil_de_outra_ilpi_segue_404(api_db):
    async def operation(client, db):
        a = await _ilpi_com_padroes(db)
        b = await _ilpi_com_padroes(db)
        gestor = await _usuario_no_perfil(db, a, await _perfil_local(db, a.id, "ilpi_admin"), "Gestora A")
        enf_b = await _perfil_local(db, b.id, "enfermagem")
        await db.commit()
        h = _headers(gestor, ilpi_id=a.id)
        assert (await client.get(f"/api/perfis/{enf_b.id}/permissoes", headers=h)).status_code == 404
        r = await client.put(f"/api/perfis/{enf_b.id}/permissoes", headers=h, json={"permissoes": ["residentes:ler"]})
        assert r.status_code == 404
    _run(api_db, operation)
