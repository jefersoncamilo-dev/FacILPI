"""#339 (PR B): intercorrencia nao e sobrescrita; corrige por estorno. Leitura do prontuario auditada.

1. ``POST /intercorrencias/{id}/estornar``: motivo obrigatorio, autor/tenant/residente
   da sessao e do original, original intacto, substituto opcional (abre de novo,
   ``ocorrido_em`` do original por padrao), auditoria; 403 sem a chave ou em escopo
   global, 404 de outra ILPI, 409 no segundo estorno. ``PATCH`` responde 410 e
   encerrar uma estornada responde 409.
2. Leitores: alerta, dashboard, passagem (``estornado``), prontuario (marca).
3. D3: um ``prontuario.acesso`` por abertura (primeira pagina), nunca em 403/404
   nem nas paginas seguintes.
4. Migration 041: colunas, CHECK, substituto unico do mesmo residente, chave so
   para Enfermagem e RT, downgrade recusa historico de estorno.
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
from .test_alertas_gestor import _agora, _alertas, _por_regra, _residente
from .test_alertas_operacionais import _institucional
from .test_d2_rotina import _headers, _new_id, _new_institution, _create_ilpi_user
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from .test_operacao_escala import _ok
from .test_passagem_plantao import URL as PASSAGENS, _cenario
from src.infrastructure import models as m

ANTES = "040_estorno_avaliacao_sinal"
HEAD = "041_estorno_intercorrencia"
CHAVE = "intercorrencias:corrigir"
CLINICO = {
    "residentes:ler", "intercorrencias:ler", "intercorrencias:criar", "intercorrencias:atualizar", CHAVE,
    "alertas:ler",
}


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    # A API usa os modelos atuais (a 044 acrescentou colunas em avaliacoes, lidas pela central de alertas).
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _ilpi(db, nome="ILPI 339b", permissions=CLINICO):
    ilpi = _new_institution(nome)
    user = await _create_ilpi_user(db, ilpi, permissions=permissions)
    residente = await _residente(db, ilpi.id, "Residente 339b")
    await db.commit()
    return ilpi, user, residente, _headers(user, ilpi_id=ilpi.id)


async def _trilha(db, acao, registro_id):
    return (await db.scalars(select(m.Auditoria).where(
        m.Auditoria.acao == acao, m.Auditoria.registro_id == registro_id))).all()


async def _criar(client, h, residente_id, **extra):
    corpo = {"residente_id": residente_id, "tipo": "Queda", "categoria": "queda", "gravidade": "grave",
             "ocorrido_em": (_agora() - timedelta(hours=1)).isoformat()}
    corpo.update(extra)
    r = await client.post("/api/intercorrencias/", headers=h, json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


# ---- 1. Rotas ----

def test_estorno_com_substituto(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        original = await _criar(client, h, res.id, sbar_situacao="Caiu no banheiro")

        outro = await _ilpi(db, "ILPI vizinha")
        r = await client.post(f"/api/intercorrencias/{original['id']}/estornar", headers=h, json={
            "motivo": "  Gravidade registrada errada  ",
            "substituto": {"tipo": "Queda", "categoria": "queda", "gravidade": "leve", "sbar_situacao": "Escorregou sem lesao",
                           "residente_id": outro[2].id, "ilpi_id": outro[0].id, "autor_id": outro[1].id,
                           "situacao": "encerrada"}})
        assert r.status_code == 200, r.text
        est, sub = r.json()["estornado"], r.json()["substituto"]
        # Original intacto: so ganha a marca do estorno.
        assert est["id"] == original["id"] and est["gravidade"] == "grave" and est["situacao"] == "aberta"
        assert est["sbar_situacao"] == "Caiu no banheiro"
        assert est["motivo_estorno"] == "Gravidade registrada errada"
        assert est["estornado_por"] == user.id and est["estornado_em"] is not None
        # Substituto: novo, aberto, do residente original, tenant/autor da sessao, mesma hora do fato.
        assert sub["id"] != original["id"] and sub["substitui_id"] == original["id"]
        assert sub["residente_id"] == res.id and sub["autor_id"] == user.id
        assert sub["gravidade"] == "leve" and sub["situacao"] == "aberta"
        assert sub["ocorrido_em"][:16] == original["ocorrido_em"][:16]
        linha = await db.scalar(select(m.Intercorrencia).where(m.Intercorrencia.id == sub["id"]))
        assert linha.ilpi_id == ilpi.id

        [estorno] = await _trilha(db, "intercorrencias.estornar", original["id"])
        assert estorno.usuario_id == user.id and estorno.ilpi_id == ilpi.id
        assert json.loads(estorno.valores_posteriores)["motivo_estorno"] == "Gravidade registrada errada"
        assert len(await _trilha(db, "intercorrencias.criar", sub["id"])) == 1

        r = await client.post(f"/api/intercorrencias/{original['id']}/estornar", headers=h, json={"motivo": "De novo"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "REGISTRO_JA_ESTORNADO"

        # Estornada nao encerra; o substituto, sim.
        r = await client.post(f"/api/intercorrencias/{original['id']}/encerrar", headers=h, json={"desfecho": "x"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "REGISTRO_JA_ESTORNADO"
        assert (await db.scalar(select(m.Intercorrencia.situacao).where(m.Intercorrencia.id == original["id"]))) == "aberta"
        r = await client.post(f"/api/intercorrencias/{sub['id']}/encerrar", headers=h, json={"desfecho": "Sem lesao"})
        assert r.status_code == 200, r.text

        # PATCH nao sobrescreve mais.
        r = await client.patch(f"/api/intercorrencias/{sub['id']}", headers=h, json={"gravidade": "grave"})
        assert r.status_code == 410, r.text
        assert (await db.scalar(select(m.Intercorrencia.gravidade).where(m.Intercorrencia.id == sub["id"]))) == "leve"
    asyncio.run(_client(api_db, op))


def test_estorno_recusas(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        it = await _criar(client, h, res.id)
        url = f"/api/intercorrencias/{it['id']}/estornar"

        for corpo in ({}, {"motivo": ""}, {"motivo": "   "}):
            assert (await client.post(url, headers=h, json=corpo)).status_code == 422, corpo
        # Substituto com fato no futuro ou sem tipo: 422, nada estornado.
        futuro = (_agora() + timedelta(hours=2)).isoformat()
        for sub in ({"tipo": "Queda", "categoria": "queda", "gravidade": "leve", "ocorrido_em": futuro}, {"tipo": " ", "categoria": "outra", "gravidade": "leve"}):
            r = await client.post(url, headers=h, json={"motivo": "x", "substituto": sub})
            assert r.status_code == 422, r.text

        # Sem a chave de correcao: 403 (cuidador, ilpi_admin).
        sem = await _create_ilpi_user(db, ilpi, permissions=CLINICO - {CHAVE}, profile_key="sem_correcao")
        await db.commit()
        assert (await client.post(url, headers=_headers(sem, ilpi_id=ilpi.id), json={"motivo": "x"})).status_code == 403
        # Escopo global nao estorna registro clinico.
        assert (await client.post(url, headers=_headers(user, scope="global"), json={"motivo": "x"})).status_code == 403

        # Outra ILPI: mesmo 404 de id inexistente.
        _, _, _, h_outra = await _ilpi(db, "ILPI outra")
        for alvo in (url, f"/api/intercorrencias/{_new_id()}/estornar"):
            r = await client.post(alvo, headers=h_outra, json={"motivo": "x"})
            assert r.status_code == 404 and r.json()["detail"]["code"] == "RESOURCE_NOT_FOUND"

        assert (await db.scalar(select(m.Intercorrencia.estornado_em).where(m.Intercorrencia.id == it["id"]))) is None
        assert await _trilha(db, "intercorrencias.estornar", it["id"]) == []
        assert (await db.scalar(select(m.Intercorrencia.id).where(m.Intercorrencia.substitui_id == it["id"]))) is None
    asyncio.run(_client(api_db, op))


def test_estorno_de_encerrada_nao_reabre(api_db):
    # Revisao do PR #341 (opcao a): corrigir a gravidade de uma queda ja encerrada
    # nao pode criar intercorrencia aberta (alerta critico/prolongado, Meu Plantao).
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, permissions=CLINICO | {"plantao:ler"})
        antiga = await _criar(client, h, res.id, gravidade="leve",
                              ocorrido_em=(_agora() - timedelta(days=3)).isoformat())
        await _ok(await client.post(f"/api/intercorrencias/{antiga['id']}/encerrar", headers=h,
                                    json={"desfecho": "Sem lesao, observada"}))
        sub = (await _ok(await client.post(f"/api/intercorrencias/{antiga['id']}/estornar", headers=h, json={
            "motivo": "Era grave", "substituto": {"tipo": "Queda", "categoria": "queda", "gravidade": "grave"}})))["substituto"]
        assert (sub["situacao"], sub["desfecho"], sub["gravidade"]) == ("encerrada", "Sem lesao, observada", "grave")
        assert sub["ocorrido_em"][:16] == antiga["ocorrido_em"][:16]

        alertas = await _alertas(client, h)
        assert not [a for a in alertas["alertas"] if a["referencia_id"] in (antiga["id"], sub["id"])]
        assert (await _ok(await client.get("/api/dashboard/resumo", headers=h)))["intercorrencias_abertas"] == 0
        plantao = await _ok(await client.get("/api/plantao/", headers=h))
        assert not [i for i in plantao if i.get("registro_id") in (antiga["id"], sub["id"])]
        # Ja encerrado: encerrar de novo segue 409.
        r = await client.post(f"/api/intercorrencias/{sub['id']}/encerrar", headers=h, json={"desfecho": "x"})
        assert r.status_code == 409
    asyncio.run(_client(api_db, op))


# ---- 2. Leitores ----

def test_estornada_some_de_alerta_e_dashboard_e_fica_marcada_no_prontuario(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        errada = await _criar(client, h, res.id)
        isolada = await _criar(client, h, res.id, tipo="Febre")
        graves = {a["referencia_id"] for a in _por_regra(await _alertas(client, h), "intercorrencia_grave_aberta")}
        assert {errada["id"], isolada["id"]} <= graves
        assert (await _ok(await client.get("/api/dashboard/resumo", headers=h)))["intercorrencias_abertas"] == 2

        sub = (await _ok(await client.post(f"/api/intercorrencias/{errada['id']}/estornar", headers=h, json={
            "motivo": "Era leve", "substituto": {"tipo": "Queda", "categoria": "queda", "gravidade": "leve"}})))["substituto"]
        await _ok(await client.post(f"/api/intercorrencias/{isolada['id']}/estornar", headers=h,
                                    json={"motivo": "Residente errado"}))

        graves = {a["referencia_id"] for a in _por_regra(await _alertas(client, h), "intercorrencia_grave_aberta")}
        assert not graves & {errada["id"], isolada["id"], sub["id"]}
        assert (await _ok(await client.get("/api/dashboard/resumo", headers=h)))["intercorrencias_abertas"] == 1

        r = await client.get(f"/api/residentes/{res.id}/prontuario", headers=h, params={"origem": "intercorrencia"})
        eventos = {e["registro_id"]: e for e in (await _ok(r))["items"]}
        assert eventos[errada["id"]]["estornado"] and eventos[errada["id"]]["substituido_por"] == sub["id"]
        assert eventos[errada["id"]]["motivo_estorno"] == "Era leve"
        assert eventos[sub["id"]]["substituto"] and not eventos[sub["id"]]["estornado"]
        assert eventos[isolada["id"]]["estornado"] and not eventos[isolada["id"]]["substituido"]
    asyncio.run(_client(api_db, op))


def test_passagem_mostra_intercorrencia_estornada_como_estornada(api_db):
    async def op(client, db):
        ilpi, hg, ala_b, x = await _cenario(client, db)
        _, h_ana, _ = await _institucional(db, ilpi, "cuidador")
        _, h_ju, _ = await _institucional(db, ilpi, "enfermagem")
        await _ok(await client.post("/api/plantoes/iniciar", headers=h_ana, json={"area_ids": [ala_b["id"]]}), 201)
        await _ok(await client.post(PASSAGENS + "/", headers=h_ana, json={"encerrar_plantao": True}), 201)

        # Enfermagem estorna as duas (template ganhou a chave na 041); antes "resolvido" mentiria.
        for it in (x["grave"], x["leve"]):
            await _ok(await client.post(f"/api/intercorrencias/{it.id}/estornar", headers=h_ju, json={"motivo": "Lancada errada"}))
        [pendente] = await _ok(await client.get(PASSAGENS + "/", headers=h_ju))
        situacao = {(i["origem"], i["referencia_id"]): i["situacao_atual"] for i in pendente["itens"]}
        assert situacao[("alerta", x["grave"].id)] == "estornado"
        assert situacao[("intercorrencia", x["leve"].id)] == "estornado"
        assert situacao[("atividade", x["ocorrencia"].id)] == "aberto"
        # E a previa nova nao traz mais as estornadas.
        await _ok(await client.post("/api/plantoes/iniciar", headers=h_ana, json={"area_ids": [ala_b["id"]]}), 201)
        previa = await _ok(await client.get(f"{PASSAGENS}/previa", headers=h_ana))
        refs = {i["referencia_id"] for i in previa["itens"]}
        assert not refs & {x["grave"].id, x["leve"].id}
    asyncio.run(_client(api_db, op))


# ---- 3. D3: leitura do prontuario auditada ----

def test_prontuario_acesso_auditado_uma_vez_por_abertura(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        for n in range(3):
            await _criar(client, h, res.id, tipo=f"Evento {n}", gravidade="leve")
        url = f"/api/residentes/{res.id}/prontuario"
        p1 = await _ok(await client.get(url, headers=h, params={"limit": 1}))
        assert p1["has_more"]
        await _ok(await client.get(url, headers=h, params={"limit": 1, "cursor": p1["next_cursor"]}))
        [acesso] = await _trilha(db, "prontuario.acesso", res.id)
        assert acesso.usuario_id == user.id and acesso.ilpi_id == ilpi.id and acesso.entidade == "residentes"
        # Sem valor clinico na trilha: so as origens lidas.
        assert set(json.loads(acesso.valores_posteriores)) == {"origens"}

        # 404 de outra ILPI e 403 sem permissao nao geram acesso.
        _, _, res_outra, h_outra = await _ilpi(db, "ILPI outra")
        assert (await client.get(f"/api/residentes/{res.id}/prontuario", headers=h_outra)).status_code == 404
        sem = await _create_ilpi_user(db, ilpi, permissions={"alertas:ler"}, profile_key="sem_prontuario")
        await db.commit()
        assert (await client.get(url, headers=_headers(sem, ilpi_id=ilpi.id))).status_code == 403
        assert len(await _trilha(db, "prontuario.acesso", res.id)) == 1
        assert await _trilha(db, "prontuario.acesso", res_outra.id) == []

        # Nova abertura, nova linha.
        await _ok(await client.get(url, headers=h))
        assert len(await _trilha(db, "prontuario.acesso", res.id)) == 2
    asyncio.run(_client(api_db, op))


# ---- 4. Migration 041 ----

async def _seed(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-339', 'ILPI 339')"))
    for rid in ("r-339", "r-340"):
        await connection.execute(text(
            f"INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) VALUES ('{rid}', 'i-339', 'R', '1940-01-01')"))
    await connection.execute(text(
        "INSERT INTO users (id, email, nome, password_hash, ativo) VALUES ('u-339', 'u339@example.test', 'U', 'x', TRUE)"))
    await connection.execute(text(
        "INSERT INTO intercorrencias (id, residente_id, ilpi_id, tipo, gravidade, situacao, data, ocorrido_em) "
        "VALUES ('n-339', 'r-339', 'i-339', 'Queda', 'grave', 'aberta', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))


def _insere_sub(nid, rid):
    return text(
        "INSERT INTO intercorrencias (id, residente_id, ilpi_id, tipo, gravidade, situacao, data, ocorrido_em, substitui_id) "
        f"VALUES ('{nid}', '{rid}', 'i-339', 'Queda', 'leve', 'aberta', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'n-339')")


def test_041_constraints_e_grants(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)

    async def verify(connection):
        assert (await connection.execute(text(
            "SELECT gravidade, estornado_em FROM intercorrencias WHERE id = 'n-339'"))).one() == ("grave", None)
        for valores in ("estornado_em = CURRENT_TIMESTAMP",
                        "estornado_em = CURRENT_TIMESTAMP, estornado_por = 'u-339', motivo_estorno = '  '"):
            with pytest.raises((IntegrityError, DBAPIError)):
                async with connection.begin_nested():
                    await connection.execute(text(f"UPDATE intercorrencias SET {valores} WHERE id = 'n-339'"))
        await connection.execute(_insere_sub("n-340", "r-339"))
        for nid, rid in (("n-341", "r-339"), ("n-342", "r-340")):  # segundo substituto; outro residente
            with pytest.raises(IntegrityError):
                async with connection.begin_nested():
                    await connection.execute(_insere_sub(nid, rid))
        perfis = (await connection.execute(text(
            "SELECT DISTINCT p.chave FROM perfil_permissoes pp JOIN perfis p ON p.id = pp.perfil_id "
            "JOIN permissoes pe ON pe.id = pp.permissao_id WHERE pe.chave = 'intercorrencias:corrigir'"))).scalars().all()
        assert set(perfis) == {"enfermagem", "responsavel_tecnico"}
    asyncio.run(_connection(migration_db, verify))


def test_041_downgrade_recusa_estorno_e_reaplica(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)
    _migrate(migration_db, ANTES, "downgrade")

    async def sem_chave(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert (await connection.execute(text(
            "SELECT count(*) FROM permissoes WHERE chave = 'intercorrencias:corrigir'"))).scalar_one() == 0
        assert (await connection.execute(text("SELECT gravidade FROM intercorrencias WHERE id = 'n-339'"))).scalar_one() == "grave"
    asyncio.run(_connection(migration_db, sem_chave))

    _migrate(migration_db, HEAD)

    async def estornar(connection):
        await connection.execute(text(
            "UPDATE intercorrencias SET estornado_em = CURRENT_TIMESTAMP, estornado_por = 'u-339', motivo_estorno = 'erro' WHERE id = 'n-339'"))
    asyncio.run(_connection(migration_db, estornar))
    _migrate(migration_db, ANTES, "downgrade", success=False)
