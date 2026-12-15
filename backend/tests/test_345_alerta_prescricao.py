"""#345 (Sprint 1, PR B): alerta de alergia e duplicidade na prescricao.

1. Casamento (D2): nome/principio ativo normalizados, palavra inteira.
2. Alergia: o rascunho ja traz o alerta; ativar sem confirmacao = 409
   ``MEDICACAO_ALERTA_PENDENTE`` sem efeito; confirmacao que nao cobre
   exatamente os alertas = 409; justificativa obrigatoria (422); confirmacao
   gravada (autor da sessao), auditada e append-only.
3. Duplicidade (D5): ativa e suspensa exigem confirmacao; rascunho so informa;
   substituir nao conta a versao anterior.
4. D4: sem ``prescricoes:confirmar_alerta`` a pessoa ve o alerta mas nao confirma (403).
5. D6: texto legado sem alergia estruturada gera alerta; "nega" estruturado encerra.
6. Migration 043: grants, CHECKs, append-only, downgrade recusa historico.
"""

import asyncio
import os
from zoneinfo import ZoneInfo
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from .banco_modelo import migrar_de_modelo
from .test_alertas_gestor import _residente
from .test_d2_rotina import _create_ilpi_user, _headers, _new_institution
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.application.medicacao import _contem, _termos
from src.infrastructure import models as m
from .revisoes import ESQUEMA_DOS_MODELOS

ANTES = "042_alergias_residente"
HEAD = "043_alertas_prescricao"
MED, PRE, ALG = "/api/medicamentos/", "/api/prescricoes/", "/api/alergias/"
BASE = {"residentes:ler", "medicamentos:ler", "medicamentos:criar", "prescricoes:ler", "prescricoes:criar",
        "prescricoes:atualizar", "doses_previstas:ler", "alergias:ler", "alergias:registrar"}
CLINICO = BASE | {"prescricoes:confirmar_alerta"}
PENDENTE = "MEDICACAO_ALERTA_PENDENTE"


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    # Schema que os modelos mapeiam (tests/revisoes.py): a 054 mudou `residentes`.
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _ilpi(db, permissions=CLINICO, nome="Residente 345"):
    ilpi = _new_institution("ILPI 345")
    user = await _create_ilpi_user(db, ilpi, permissions=permissions)
    residente = await _residente(db, ilpi.id, nome)
    await db.commit()
    return ilpi, user, residente, _headers(user, ilpi_id=ilpi.id)


async def _post(client, path, h, corpo, status=201):
    r = await client.post(path, headers=h, json=corpo)
    assert r.status_code == status, r.text
    return r.json()


async def _medicamento(client, h, nome, principio=None):
    return await _post(client, MED, h, {"nome": nome, **({"principio_ativo": principio} if principio else {})})


def _hoje():
    # E1.1 (#371): a data da prescricao e o dia local da ILPI (fuso padrao).
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()


def _agenda(**extra):
    return {"horarios": ["23:59"], "timezone": "UTC", "vigencia_inicio": datetime.now(timezone.utc).isoformat(), **extra}


async def _rascunho(client, h, residente_id, medicamento):
    return await _post(client, PRE, h, {
        "residente_id": residente_id, "medicamento_id": medicamento["id"], "prescritor_nome": "Dra Sintetica",
        "prescritor_categoria": "medico", "dose": "1", "unidade": "comprimido", "via": "oral", "inicio": _hoje()})


async def _ativar(client, h, pid, status=200, **extra):
    r = await client.post(f"{PRE}{pid}/ativar", headers=h, json=_agenda(**extra))
    assert r.status_code == status, r.text
    return r.json()


def _chaves(alertas, requer=True):
    return sorted(a["chave"] for a in alertas if a["requer_confirmacao"] is requer)


async def _confirmados(db, pid):
    return (await db.scalars(select(m.PrescricaoAlerta).where(m.PrescricaoAlerta.prescricao_id == pid))).all()


# ---- 1. Casamento ----

def test_termos_e_contem():
    assert _termos("  DIPIRONA  Sódica 500mg ") == "dipirona sodica 500mg"
    assert _termos("Ácido acetilsalicílico, 100 mg") == "acido acetilsalicilico 100 mg"
    assert _contem("dipirona", "dipirona sodica 500mg")
    assert not _contem("dipi", "dipirona sodica")       # palavra inteira
    assert not _contem("", "dipirona") and not _contem("dipirona", "")


# ---- 2. Alergia ----

def test_alergia_exige_confirmacao_registrada(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        alergia = await _post(client, ALG, h, {"residente_id": res.id, "tipo": "medicamento",
                                               "substancia": "Dipirona", "gravidade": "grave"})
        med = await _medicamento(client, h, "Novalgina", "Dipirona Sódica")
        rascunho = await _rascunho(client, h, res.id, med)
        # O rascunho ja avisa; criar continua livre.
        assert _chaves(rascunho["alertas"]) == [f"alergia:{alergia['id']}"]
        assert rascunho["alertas"][0]["tipo"] == "alergia" and "Dipirona" in rascunho["alertas"][0]["texto"]

        # Sem confirmacao: 409 com os alertas, e nada muda.
        r = await client.post(f"{PRE}{rascunho['id']}/ativar", headers=h, json=_agenda())
        assert r.status_code == 409 and r.json()["detail"]["code"] == PENDENTE
        assert _chaves(r.json()["detail"]["alertas"]) == [f"alergia:{alergia['id']}"]
        # Confirmacao que nao cobre exatamente os alertas atuais: 409.
        for chaves in (["alergia:outra"], [f"alergia:{alergia['id']}", "duplicidade:x"]):
            r = await client.post(f"{PRE}{rascunho['id']}/ativar", headers=h,
                                  json=_agenda(confirmacoes=chaves, justificativa_alerta="Avaliado"))
            assert r.status_code == 409 and r.json()["detail"]["code"] == PENDENTE
        # Justificativa obrigatoria (e so com alerta), sem repeticao.
        for extra in ({"confirmacoes": [f"alergia:{alergia['id']}"]},
                      {"justificativa_alerta": "Sem alerta"},
                      {"confirmacoes": [f"alergia:{alergia['id']}"], "justificativa_alerta": "   "},
                      {"confirmacoes": [f"alergia:{alergia['id']}"] * 2, "justificativa_alerta": "x"},
                      {"confirmacoes": [f"alergia:{alergia['id']}"], "justificativa_alerta": "x", "confirmado_por": user.id}):
            r = await client.post(f"{PRE}{rascunho['id']}/ativar", headers=h, json=_agenda(**extra))
            assert r.status_code == 422, (extra, r.text)
        atual = (await client.get(f"{PRE}{rascunho['id']}", headers=h)).json()
        assert atual["situacao"] == "rascunho" and atual["programacao"] is None
        assert await _confirmados(db, rascunho["id"]) == []

        ativa = await _ativar(client, h, rascunho["id"], confirmacoes=[f"alergia:{alergia['id']}"],
                              justificativa_alerta="Médico avaliou; reação leve no passado")
        assert ativa["situacao"] == "ativa"
        (registro,) = await _confirmados(db, rascunho["id"])
        assert registro.tipo == "alergia" and registro.referencia_id == alergia["id"]
        assert registro.confirmado_por == user.id and registro.ilpi_id == ilpi.id and registro.residente_id == res.id
        assert registro.justificativa == "Médico avaliou; reação leve no passado" and "Novalgina" in registro.texto
        # E2.7 (#387): o card mostra a justificativa e quem confirmou.
        (card,) = ativa["alertas_confirmados"]
        assert card["justificativa"] == "Médico avaliou; reação leve no passado" and card["confirmado_por_nome"] == user.nome
        trilha = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "prescricoes.confirmar_alerta", m.Auditoria.registro_id == registro.id))).all()
        assert len(trilha) == 1 and trilha[0].usuario_id == user.id

        # Append-only no banco.
        for sql in (update(m.PrescricaoAlerta).values(justificativa="trocada"),):
            with pytest.raises((IntegrityError, DBAPIError)):
                async with db.begin_nested():
                    await db.execute(sql)
        with pytest.raises((IntegrityError, DBAPIError)):
            async with db.begin_nested():
                await db.execute(text("DELETE FROM prescricao_alertas"))
        await db.rollback()
    asyncio.run(_client(api_db, op))


def test_casamento_normalizado_e_sem_alerta(api_db):
    async def op(client, db):
        _, _, res, h = await _ilpi(db)
        await _post(client, ALG, h, {"residente_id": res.id, "tipo": "medicamento",
                                     "substancia": "ácido acetilsalicílico", "gravidade": "moderada"})
        # Pelo nome, sem acento e em maiusculas.
        aas = await _rascunho(client, h, res.id, await _medicamento(client, h, "ACIDO ACETILSALICILICO 100MG"))
        assert [a["tipo"] for a in aas["alertas"]] == ["alergia"]
        # Sem relacao: nenhum alerta, ativa como antes (sem confirmacao).
        outro = await _rascunho(client, h, res.id, await _medicamento(client, h, "Paracetamol", "Paracetamol"))
        assert outro["alertas"] == []
        assert (await _ativar(client, h, outro["id"]))["situacao"] == "ativa"
        # Confirmar quando nao ha alerta e recusado (a confirmacao precisa bater com os alertas).
        terceiro = await _rascunho(client, h, res.id, await _medicamento(client, h, "Omeprazol"))
        r = await _ativar(client, h, terceiro["id"], status=409, confirmacoes=["alergia:x"], justificativa_alerta="x")
        assert r["detail"]["alertas"] == [] and "não há mais o que confirmar" in r["detail"]["message"]
    asyncio.run(_client(api_db, op))


# ---- 3. Duplicidade ----

def test_duplicidade_ativa_suspensa_rascunho_e_substituicao(api_db):
    async def op(client, db):
        _, _, res, h = await _ilpi(db)
        losartana = await _medicamento(client, h, "Losartana 50mg", "Losartana potássica")
        p1 = await _rascunho(client, h, res.id, losartana)
        assert p1["alertas"] == []
        await _ativar(client, h, p1["id"])

        # Mesmo principio ativo, outro cadastro: duplicidade com a ativa.
        generico = await _medicamento(client, h, "Cozaar", "LOSARTANA POTASSICA")
        p2 = await _rascunho(client, h, res.id, generico)
        assert _chaves(p2["alertas"]) == [f"duplicidade:{p1['id']}"]
        # Rascunho do mesmo medicamento entra so como informacao.
        p3 = await _rascunho(client, h, res.id, losartana)
        assert _chaves(p3["alertas"]) == [f"duplicidade:{p1['id']}"]
        assert _chaves(p3["alertas"], requer=False) == [f"rascunho:{p2['id']}"]

        # Suspensa continua contando.
        await _post(client, f"{PRE}{p1['id']}/suspender", h, {"motivo": "Pausa"}, 200)
        r = await client.post(f"{PRE}{p2['id']}/ativar", headers=h, json=_agenda())
        assert r.status_code == 409 and _chaves(r.json()["detail"]["alertas"]) == [f"duplicidade:{p1['id']}"]

        # Substituir a propria p1 pelo mesmo medicamento: a versao anterior nao conta.
        nova = await _post(client, f"{PRE}{p1['id']}/substituir", h, {
            "motivo": "Ajuste de dose",
            "prescricao": {"residente_id": res.id, "medicamento_id": losartana["id"], "prescritor_nome": "Dra Sintetica",
                           "prescritor_categoria": "medico", "dose": "2", "unidade": "comprimido", "via": "oral",
                           "inicio": _hoje()},
            "programacao": _agenda()})
        assert nova["situacao"] == "ativa" and nova["anterior_id"] == p1["id"]

        # Agora p2 duplica a nova versao; confirmando, ativa.
        chave = f"duplicidade:{nova['id']}"
        r = await client.post(f"{PRE}{p2['id']}/ativar", headers=h, json=_agenda())
        assert r.status_code == 409 and _chaves(r.json()["detail"]["alertas"]) == [chave]
        await _ativar(client, h, p2["id"], confirmacoes=[chave], justificativa_alerta="Troca de marca em transição")
        assert [a.tipo for a in await _confirmados(db, p2["id"])] == ["duplicidade"]
    asyncio.run(_client(api_db, op))


# ---- 4. Permissao ----

def test_sem_chave_ve_alerta_mas_nao_confirma(api_db):
    async def op(client, db):
        ilpi, _, res, h = await _ilpi(db, permissions=BASE)
        await _post(client, ALG, h, {"residente_id": res.id, "tipo": "medicamento",
                                     "substancia": "Dipirona", "gravidade": "leve"})
        p = await _rascunho(client, h, res.id, await _medicamento(client, h, "Dipirona"))
        r = await client.post(f"{PRE}{p['id']}/ativar", headers=h, json=_agenda())
        assert r.status_code == 409 and r.json()["detail"]["code"] == PENDENTE
        chaves = _chaves(r.json()["detail"]["alertas"])
        r = await client.post(f"{PRE}{p['id']}/ativar", headers=h,
                              json=_agenda(confirmacoes=chaves, justificativa_alerta="Tentativa"))
        assert r.status_code == 403
        assert (await client.get(f"{PRE}{p['id']}", headers=h)).json()["situacao"] == "rascunho"
        assert await _confirmados(db, p["id"]) == []
    asyncio.run(_client(api_db, op))


def test_ativacao_trava_o_residente(api_db):
    """Revisao do PR #348: sem travar o residente, duas ativacoes simultaneas (ou ativacao +
    registro de alergia) leem o estado antigo e passam sem alerta. So o PostgreSQL tem
    escrita concorrente de verdade; no SQLite as escritas ja sao serializadas."""
    if "postgresql" not in str(_url(api_db)):
        pytest.skip("concorrencia real so no PostgreSQL")

    async def op(client, db):
        _, _, res, h = await _ilpi(db)
        losartana = await _medicamento(client, h, "Losartana")
        p1 = await _rascunho(client, h, res.id, losartana)
        p2 = await _rascunho(client, h, res.id, losartana)
        # Outra transacao segura o residente (como faz o registro de alergia).
        await db.execute(select(m.Residente.id).where(m.Residente.id == res.id).with_for_update())
        tarefa = asyncio.create_task(client.post(f"{PRE}{p1['id']}/ativar", headers=h, json=_agenda()))
        await asyncio.sleep(1.5)
        assert not tarefa.done(), "a ativacao deveria esperar a trava do residente"
        await db.rollback()
        assert (await tarefa).status_code == 200
        # A segunda ativacao ve a primeira ja ativa: duplicidade exige confirmacao.
        r = await client.post(f"{PRE}{p2['id']}/ativar", headers=h, json=_agenda())
        assert r.status_code == 409 and _chaves(r.json()["detail"]["alertas"]) == [f"duplicidade:{p1['id']}"]
    asyncio.run(_client(api_db, op))


# ---- 5. Texto legado ----

def test_texto_legado_gera_alerta_ate_haver_registro_estruturado(api_db):
    async def op(client, db):
        _, _, res, h = await _ilpi(db)
        await db.execute(update(m.Residente).where(m.Residente.id == res.id).values(alergias="  dipirona?  "))
        await db.commit()
        med = await _medicamento(client, h, "Paracetamol")
        p = await _rascunho(client, h, res.id, med)
        assert _chaves(p["alertas"]) == [f"alergia_texto_livre:{res.id}"]
        assert "dipirona?" in p["alertas"][0]["texto"]
        # "Nega alergias conhecidas" estruturado encerra o alerta do texto livre.
        await _post(client, ALG, h, {"residente_id": res.id, "tipo": "nenhuma_conhecida"})
        assert (await _ativar(client, h, p["id"]))["situacao"] == "ativa"
    asyncio.run(_client(api_db, op))


# ---- 6. Migration 043 ----

async def _seed(connection):
    for sql in (
        "INSERT INTO instituicoes (id, razao_social) VALUES ('i-345', 'ILPI 345')",
        "INSERT INTO instituicoes (id, razao_social) VALUES ('i-346', 'ILPI 346')",
        "INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) VALUES ('r-345', 'i-345', 'R', '1940-01-01')",
        "INSERT INTO users (id, email, nome, password_hash, ativo) VALUES ('u-345', 'u345@example.test', 'U', 'x', TRUE)",
        "INSERT INTO medicamentos (id, ilpi_id, nome, situacao) VALUES ('m-345', 'i-345', 'Dipirona', 'ativo')",
        "INSERT INTO prescricoes (id, residente_id, ilpi_id, medicamento_id, prescritor, dose, inicio, situacao) "
        "VALUES ('p-345', 'r-345', 'i-345', 'm-345', 'Dra', '1', '2026-12-01', 'rascunho')",
    ):
        await connection.execute(text(sql))


def _insere(aid, *, ilpi="i-345", tipo="alergia", justificativa="'Avaliado'"):
    return text(
        "INSERT INTO prescricao_alertas (id, ilpi_id, residente_id, prescricao_id, tipo, chave, texto, justificativa, "
        f"confirmado_por, confirmado_em) VALUES ('{aid}', '{ilpi}', 'r-345', 'p-345', '{tipo}', '{tipo}:{aid}', "
        f"'texto', {justificativa}, 'u-345', CURRENT_TIMESTAMP)")


def test_043_constraints_grants_append_only(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)

    async def verify(connection):
        await connection.execute(_insere("a-1"))
        for sql in (_insere("x-1", tipo="interacao"), _insere("x-2", justificativa="'  '"),
                    _insere("x-3", ilpi="i-346"), text("UPDATE prescricao_alertas SET justificativa = 'outra'"),
                    text("DELETE FROM prescricao_alertas"), _insere("a-1")):
            with pytest.raises((IntegrityError, DBAPIError)):
                async with connection.begin_nested():
                    await connection.execute(sql)
        perfis = set((await connection.execute(text(
            "SELECT DISTINCT p.chave FROM perfil_permissoes pp JOIN perfis p ON p.id = pp.perfil_id "
            "JOIN permissoes pe ON pe.id = pp.permissao_id WHERE pe.chave = 'prescricoes:confirmar_alerta'"))).scalars().all())
        assert perfis == {"enfermagem", "medico", "responsavel_tecnico"}
    asyncio.run(_connection(migration_db, verify))


def test_043_downgrade_recusa_historico_e_reaplica(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)
    _migrate(migration_db, ANTES, "downgrade")

    async def sem_tabela(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert (await connection.execute(text(
            "SELECT count(*) FROM permissoes WHERE chave = 'prescricoes:confirmar_alerta'"))).scalar_one() == 0
    asyncio.run(_connection(migration_db, sem_tabela))

    _migrate(migration_db, HEAD)
    asyncio.run(_connection(migration_db, lambda c: c.execute(_insere("a-1"))))
    _migrate(migration_db, ANTES, "downgrade", success=False)
