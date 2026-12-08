"""#354 (Sprint 2, PR A): escalas do catalogo com escore calculado no servidor.

1. Catalogo: faixas cobrem toda pontuacao possivel; calculo nos limites de cada faixa.
2. ``POST /avaliacoes/``: respostas -> pontuacao/classificacao; 422 para item
   faltando, item desconhecido, opcao invalida, escore enviado junto, escala
   desconhecida e nome divergente; avaliacao livre segue ``informado``;
   auditoria com codigo, versao e origem; ``GET /avaliacoes/instrumentos``.
3. Estorno: o substituto passa pela mesma regra.
4. D5: admissao e alerta de vencida tratam nome antigo e canonico como a mesma escala.
5. Migration 044: existentes viram ``informado``, CHECK, downgrade recusa calculado.
"""

import asyncio
import itertools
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
from src.application import escalas
from src.infrastructure import models as m

ANTES = "043_alertas_prescricao"
HEAD = "044_escore_avaliacao"
CLINICO = {"residentes:ler", "avaliacoes:ler", "avaliacoes:criar", "avaliacoes:corrigir"}
URL = "/api/avaliacoes/"


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


async def _ilpi(db, nome="ILPI 354", permissions=CLINICO):
    ilpi = _new_institution(nome)
    user = await _create_ilpi_user(db, ilpi, permissions=permissions)
    residente = await _residente(db, ilpi.id, "Residente 354")
    await db.commit()
    return ilpi, user, residente, _headers(user, ilpi_id=ilpi.id)


def _todas(codigo, opcao_por_item):
    """Respostas com a opcao de pontos dados por item (funcao item -> codigo da opcao)."""
    return {item["codigo"]: opcao_por_item(item) for item in escalas.obter(codigo)["itens"]}


def _com_pontos(codigo, alvo):
    """Alguma combinacao de respostas que soma ``alvo`` (busca exaustiva; escalas pequenas)."""
    itens = escalas.obter(codigo)["itens"]
    for combinacao in itertools.product(*[item["opcoes"] for item in itens]):
        if sum(o["pontos"] for o in combinacao) == alvo:
            return {item["codigo"]: o["codigo"] for item, o in zip(itens, combinacao)}
    raise AssertionError(f"{codigo}: nenhuma combinacao soma {alvo}")


# ---- 1. Catalogo ----

def test_catalogo_faixas_cobrem_toda_pontuacao_possivel():
    assert set(escalas.CATALOGO) == {"katz", "lawton", "braden", "morse"}
    for inst in escalas.listar():
        assert inst["versao"] and inst["tipo"] and inst["instrumento"]
        faixas = sorted(inst["faixas"], key=lambda f: f["min"])
        # Sem buraco nem sobreposicao, do minimo ao maximo da escala.
        assert faixas[0]["min"] == inst["pontuacao_minima"] and faixas[-1]["max"] == inst["pontuacao_maxima"]
        for a, b in zip(faixas, faixas[1:]):
            assert b["min"] == a["max"] + 1, (inst["codigo"], a, b)
        for item in inst["itens"]:
            codigos = [o["codigo"] for o in item["opcoes"]]
            assert len(codigos) == len(set(codigos)) >= 2
    extremos = {"katz": (0, 6), "lawton": (7, 21), "braden": (6, 23), "morse": (0, 125)}
    assert {i["codigo"]: (i["pontuacao_minima"], i["pontuacao_maxima"]) for i in escalas.listar()} == extremos


ESPERADO = {
    "katz": [(0, "Dependência importante"), (2, "Dependência importante"), (3, "Dependência parcial"),
             (4, "Dependência parcial"), (5, "Independente"), (6, "Independente")],
    "lawton": [(7, "Dependência total"), (8, "Dependência parcial"), (20, "Dependência parcial"), (21, "Independente")],
    "braden": [(6, "Risco muito alto"), (9, "Risco muito alto"), (10, "Risco alto"), (12, "Risco alto"),
               (13, "Risco moderado"), (14, "Risco moderado"), (15, "Risco baixo"), (18, "Risco baixo"),
               (19, "Sem risco"), (23, "Sem risco")],
    "morse": [(0, "Risco baixo"), (20, "Risco baixo"), (25, "Risco moderado"), (40, "Risco moderado"),
              (45, "Risco alto"), (125, "Risco alto")],
}


@pytest.mark.parametrize("codigo", sorted(ESPERADO))
def test_calculo_nos_limites_das_faixas(codigo):
    inst = escalas.obter(codigo)
    for pontos, classificacao in ESPERADO[codigo]:
        assert escalas.calcular(inst, _com_pontos(codigo, pontos)) == (float(pontos), classificacao)


def test_codigo_canonico_reconhece_grafias_antigas():
    assert escalas.codigo_canonico("Katz") == "katz"
    assert escalas.codigo_canonico("ÍNDICE DE KATZ") == "katz"
    assert escalas.codigo_canonico("Funcional", "katz (AVD)") == "katz"
    assert escalas.codigo_canonico("Escala de Braden") == "braden"
    assert escalas.codigo_canonico("Lawton e Brody") == "lawton"
    assert escalas.codigo_canonico("Queda", "Morse") == "morse"
    # Grafias da homologacao (consulta D5, 08/12/2026), inclusive a categoria trocada:
    # vale a escala do instrumento (decisao de 08/12/2026).
    assert escalas.codigo_canonico("Funcional", "Katz") == "katz"
    assert escalas.codigo_canonico("Risco de queda", "Morse") == "morse"
    assert escalas.codigo_canonico("Risco de queda", "Katz") == "katz"
    # Ambiguo ou fora do catalogo: comparacao por texto exato, como antes.
    assert escalas.codigo_canonico("Katz", "Lawton") is None
    assert escalas.codigo_canonico("Social", "Entrevista") is None
    assert escalas.codigo_canonico(None, None) is None
    assert escalas.codigo_canonico("Katzenberg") is None


# ---- 2. Criacao ----

def test_cria_escala_calculada_e_audita(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        respostas = _todas("braden", lambda item: item["opcoes"][0]["codigo"])  # todos os itens no pior: 6
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "instrumento_codigo": "braden",
                                                    "respostas": respostas, "validade": "2027-06-01"})
        assert r.status_code == 201, r.text
        corpo = r.json()
        assert corpo["pontuacao"] == 6 and corpo["classificacao"] == "Risco muito alto"
        # D5: padrao da homologacao, tipo = categoria e instrumento = escala.
        assert corpo["tipo"] == "Risco de lesão por pressão" and corpo["instrumento"] == "Braden"
        assert corpo["instrumento_codigo"] == "braden" and corpo["instrumento_versao"] == "1"
        assert corpo["escore_origem"] == "calculado"
        assert json.loads(corpo["respostas"]) == respostas
        assert corpo["autor_id"] == user.id

        [trilha] = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "avaliacoes.criar", m.Auditoria.registro_id == corpo["id"]))).all()
        posteriores = json.loads(trilha.valores_posteriores)
        assert posteriores["instrumento_codigo"] == "braden" and posteriores["instrumento_versao"] == "1"
        assert posteriores["escore_origem"] == "calculado"

        # Nome enviado junto e aceito se for o canonico ou a mesma escala; grava o canonico.
        for nomes in ({"tipo": "katz"}, {"tipo": "FUNCIONAL", "instrumento": "Índice de Katz"}):
            r = await client.post(URL, headers=h, json={"residente_id": res.id, "instrumento_codigo": "katz",
                                                        **nomes, "respostas": _com_pontos("katz", 4)})
            assert r.status_code == 201, (nomes, r.text)
            assert (r.json()["tipo"], r.json()["instrumento"]) == ("Funcional", "Katz")
            assert r.json()["classificacao"] == "Dependência parcial"

        r = await client.get(URL + "instrumentos", headers=h)
        assert r.status_code == 200, r.text
        assert [i["codigo"] for i in r.json()] == ["katz", "lawton", "braden", "morse"]
        assert r.json()[0]["nome"] == "Índice de Katz (AVD)"
        assert r.json()[3]["itens"][0]["opcoes"][1] == {"codigo": "sim", "texto": "Sim", "pontos": 25}
    asyncio.run(_client(api_db, op))


def test_recusas_da_escala_do_catalogo(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        completas = _com_pontos("morse", 45)
        faltando = dict(list(completas.items())[1:])
        casos = [
            ({"respostas": completas, "pontuacao": 45}, "AVALIACAO_ESCORE_CALCULADO"),
            ({"respostas": completas, "classificacao": "Risco baixo"}, "AVALIACAO_ESCORE_CALCULADO"),
            ({"respostas": completas, "pontuacao": None}, "AVALIACAO_ESCORE_CALCULADO"),
            ({"respostas": faltando}, "AVALIACAO_RESPOSTAS_INVALIDAS"),
            ({"respostas": {**completas, "extra": "sim"}}, "AVALIACAO_RESPOSTAS_INVALIDAS"),
            ({"respostas": {**completas, "marcha": "correndo"}}, "AVALIACAO_RESPOSTAS_INVALIDAS"),
            ({"respostas": json.dumps(completas)}, "AVALIACAO_RESPOSTAS_INVALIDAS"),
            ({}, "AVALIACAO_RESPOSTAS_INVALIDAS"),
            ({"respostas": completas, "tipo": "Braden"}, "AVALIACAO_INSTRUMENTO_DIVERGENTE"),
            ({"respostas": completas, "tipo": "Funcional"}, "AVALIACAO_INSTRUMENTO_DIVERGENTE"),
            ({"respostas": completas, "instrumento": "Escala livre"}, "AVALIACAO_INSTRUMENTO_DIVERGENTE"),
        ]
        for extra, code in casos:
            r = await client.post(URL, headers=h, json={"residente_id": res.id, "instrumento_codigo": "morse", **extra})
            assert r.status_code == 422, (extra, r.text)
            assert r.json()["detail"]["code"] == code, (extra, r.text)
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "instrumento_codigo": "meem", "respostas": {}})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "AVALIACAO_INSTRUMENTO_DESCONHECIDO"
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "instrumento_codigo": "morse",
                                                    "respostas": faltando})
        assert r.json()["detail"]["itens_faltando"] == ["historico_quedas"]
        # Escopo e tenant nao mudam: residente de outra ILPI segue 404.
        _, _, res_outra, _ = await _ilpi(db, "ILPI vizinha 354")
        r = await client.post(URL, headers=h, json={"residente_id": res_outra.id, "instrumento_codigo": "morse",
                                                    "respostas": completas})
        assert r.status_code == 404 and r.json()["detail"]["code"] == "RESOURCE_NOT_FOUND"
        assert await db.scalar(select(m.Avaliacao.id).where(m.Avaliacao.ilpi_id == ilpi.id)) is None
    asyncio.run(_client(api_db, op))


def test_avaliacao_livre_segue_informada(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "tipo": "Social", "instrumento": "Entrevista",
                                                    "pontuacao": 7, "classificacao": "Boa rede de apoio",
                                                    "respostas": "texto livre"})
        assert r.status_code == 201, r.text
        corpo = r.json()
        assert corpo["escore_origem"] == "informado" and corpo["pontuacao"] == 7
        assert corpo["instrumento_codigo"] is None and corpo["instrumento_versao"] is None
        assert corpo["respostas"] == "texto livre"
        # Sem codigo e sem tipo: 422 (tipo obrigatorio na livre).
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "pontuacao": 3})
        assert r.status_code == 422, r.text
        # escore_origem/instrumento_versao vindos do cliente sao ignorados.
        r = await client.post(URL, headers=h, json={"residente_id": res.id, "tipo": "Social",
                                                    "escore_origem": "calculado", "instrumento_versao": "9"})
        assert r.status_code == 201 and r.json()["escore_origem"] == "informado"
        assert r.json()["instrumento_versao"] is None
        lista = (await client.get(URL, headers=h)).json()
        assert {a["escore_origem"] for a in lista} == {"informado"}
    asyncio.run(_client(api_db, op))


# ---- 3. Estorno ----

def test_substituto_do_estorno_segue_a_regra(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        original = (await client.post(URL, headers=h, json={
            "residente_id": res.id, "tipo": "Katz", "pontuacao": 3, "classificacao": "Dependente parcial",
            "data": "2026-11-20T10:00:00Z"})).json()
        estornar = f"{URL}{original['id']}/estornar"
        for substituto, code in (({"instrumento_codigo": "katz", "respostas": _com_pontos("katz", 5), "pontuacao": 6},
                                   "AVALIACAO_ESCORE_CALCULADO"),
                                  ({"instrumento_codigo": "katz", "respostas": {"banho": "independente"}},
                                   "AVALIACAO_RESPOSTAS_INVALIDAS")):
            r = await client.post(estornar, headers=h, json={"motivo": "Escala refeita", "substituto": substituto})
            assert r.status_code == 422 and r.json()["detail"]["code"] == code, r.text
        # Recusa nao deixa estorno pela metade.
        assert (await db.scalar(select(m.Avaliacao.estornado_em).where(m.Avaliacao.id == original["id"]))) is None

        r = await client.post(estornar, headers=h, json={"motivo": "Escala refeita", "substituto": {
            "instrumento_codigo": "katz", "respostas": _com_pontos("katz", 5)}})
        assert r.status_code == 200, r.text
        est, sub = r.json()["estornado"], r.json()["substituto"]
        assert est["escore_origem"] == "informado" and est["pontuacao"] == 3
        assert sub["escore_origem"] == "calculado" and sub["pontuacao"] == 5 and sub["classificacao"] == "Independente"
        assert sub["substitui_id"] == original["id"] and sub["data"].startswith("2026-11-20T10:00")
        [trilha] = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "avaliacoes.criar", m.Auditoria.registro_id == sub["id"]))).all()
        assert json.loads(trilha.valores_posteriores)["escore_origem"] == "calculado"
    asyncio.run(_client(api_db, op))


# ---- 4. Nome canonico (D5) ----

def test_alerta_de_vencida_junta_grafia_antiga_e_canonica(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI alerta 354", permissions={
            "alertas:ler", "avaliacoes:ler", "avaliacoes:criar", "residentes:ler"})
        res = await _residente(db, ilpi.id, "Dirce Sintetica 354")
        antiga = m.Avaliacao(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, tipo="katz", instrumento=None,
                             data=_agora() - timedelta(days=200), validade=_hoje() - timedelta(days=5))
        livre = m.Avaliacao(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, tipo="Social", instrumento="Entrevista",
                            data=_agora() - timedelta(days=200), validade=_hoje() - timedelta(days=5))
        db.add_all([antiga, livre])
        await db.commit()
        vencida = _um(await _alertas(client, h), "avaliacao_vencida", antiga.id)
        _um(await _alertas(client, h), "avaliacao_vencida", livre.id)

        r = await client.post(URL, headers=h, json={"residente_id": res.id, "instrumento_codigo": "katz",
                                                    "respostas": _com_pontos("katz", 6),
                                                    "validade": (_hoje() + timedelta(days=180)).isoformat()})
        assert r.status_code == 201, r.text
        # A Katz calculada (nome canonico) cobre a antiga ("katz"); a livre segue vencida.
        alertas = _por_regra(await _alertas(client, h), "avaliacao_vencida")
        assert [a["referencia_id"] for a in alertas] == [livre.id]
        assert vencida["id"].startswith("avaliacao_vencida:")
    asyncio.run(_client(api_db, op))


def test_id_do_alerta_de_vencida_nao_muda_para_grafia_unica(api_db):
    # Quem assumiu o alerta antes da #354 continua vendo o mesmo id.
    from src.application.alertas import _hash

    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI alerta id 354", permissions={"alertas:ler", "avaliacoes:ler"})
        res = await _residente(db, ilpi.id, "Ivone Sintetica 354")
        a = m.Avaliacao(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, tipo="Braden", instrumento="Escala de Braden",
                        data=_agora() - timedelta(days=100), validade=_hoje() - timedelta(days=1))
        db.add(a)
        await db.commit()
        alerta = _um(await _alertas(client, h), "avaliacao_vencida", a.id)
        assert alerta["id"] == f"avaliacao_vencida:{res.id}:{_hash('Braden', 'Escala de Braden')}"
    asyncio.run(_client(api_db, op))


def test_requisito_de_admissao_aceita_grafia_antiga_e_canonica():
    # Mesmo predicado usado em admissoes._verificacao (teste de unidade do criterio).
    class A:
        def __init__(self, tipo, instrumento=None, codigo=None):
            self.tipo, self.instrumento, self.instrumento_codigo = tipo, instrumento, codigo

    calculada = A("Funcional", "Katz", "katz")
    antiga = A("Escala de Katz")
    for requisito in ({"tipo": "Katz"}, {"tipo": "katz", "instrumento": None}, {"tipo": "Funcional", "instrumento": "Katz"}):
        escala = escalas.codigo_canonico(requisito["tipo"], requisito.get("instrumento"))
        assert escala == "katz"
        assert escalas.codigo_da_avaliacao(calculada) == escala == escalas.codigo_da_avaliacao(antiga)
    assert escalas.codigo_da_avaliacao(A("Social", "Entrevista")) is None


def test_admissao_cumpre_requisito_katz_com_avaliacao_calculada(api_db):
    from .test_d3_admissao import _create, _setup, URL as ADM

    async def op(client, db):
        tenant, user, resident, employee, h = await _setup(db)
        obj = await _create(client, h, resident)
        origem = "Definicao individual confirmada pela ILPI"
        # Pela escala (grafia antiga) e pela categoria (padrao da homologacao, sem epônimo).
        reqs = [{"tipo": "Escala de Katz", "origem": origem}, {"tipo": "Funcional", "origem": origem},
                {"tipo": "Risco de queda", "instrumento": "Morse", "origem": origem}]
        r = await client.post(f"{ADM}{obj['id']}/requisitos-avaliacoes", headers=h, json={
            "lock_version": obj["lock_version"], "motivo": "Definicao explicita", "avaliacoes_requeridas": reqs})
        assert r.status_code == 200, r.text
        pend = (await client.get(f"{ADM}{obj['id']}/pendencias", headers=h)).json()
        assert [x["cumprido"] for x in pend["avaliacoes_requeridas"]] == [False, False, False]
        katz = m.Avaliacao(id=_new_id(), residente_id=resident.id, ilpi_id=tenant.id, tipo="Funcional",
                           instrumento="Katz", instrumento_codigo="katz", instrumento_versao="1",
                           escore_origem="calculado", pontuacao=6, classificacao="Independente")
        db.add(katz)
        await db.commit()
        pend = (await client.get(f"{ADM}{obj['id']}/pendencias", headers=h)).json()
        assert [x["avaliacao_ids"] for x in pend["avaliacoes_requeridas"]] == [[katz.id], [katz.id], []]
    asyncio.run(_client(api_db, op))


# ---- 5. Migration 044 ----

async def _seed(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-354', 'ILPI 354')"))
    await connection.execute(text(
        "INSERT INTO residentes (id, instituicao_id, nome, data_nascimento) VALUES ('r-354', 'i-354', 'R', '1940-01-01')"))
    await connection.execute(text(
        "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, pontuacao, classificacao) "
        "VALUES ('a-354', 'r-354', 'i-354', 'Katz', 3, 'Dependente parcial')"))


def test_044_existentes_viram_informado_e_check(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)

    async def verify(connection):
        # D4: nada recalculado; a existente vira informado.
        assert tuple((await connection.execute(text(
            "SELECT pontuacao, classificacao, escore_origem, instrumento_codigo, instrumento_versao "
            "FROM avaliacoes WHERE id = 'a-354'"))).one()) == (3, "Dependente parcial", "informado", None, None)
        # Sem escore_origem no INSERT: default informado.
        await connection.execute(text(
            "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo) VALUES ('a-355', 'r-354', 'i-354', 'Social')"))
        assert (await connection.execute(text(
            "SELECT escore_origem FROM avaliacoes WHERE id = 'a-355'"))).scalar_one() == "informado"
        invalidos = (
            "'x', NULL, NULL, 3, 'c'",                       # origem fora do dominio
            "'calculado', NULL, '1', 3, 'c'",                # calculado sem codigo
            "'calculado', 'katz', NULL, 3, 'c'",             # calculado sem versao
            "'calculado', 'katz', '1', NULL, 'c'",           # calculado sem pontuacao
            "'calculado', 'katz', '1', 3, NULL",             # calculado sem classificacao
            "'informado', 'katz', NULL, 3, 'c'",             # informado apontando para o catalogo
            "'informado', NULL, '1', 3, 'c'",
        )
        for i, valores in enumerate(invalidos):
            with pytest.raises((IntegrityError, DBAPIError)):
                async with connection.begin_nested():
                    await connection.execute(text(
                        "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, escore_origem, instrumento_codigo, "
                        f"instrumento_versao, pontuacao, classificacao) VALUES ('b-{i}', 'r-354', 'i-354', 'Katz', {valores})"))
        await connection.execute(text(
            "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, escore_origem, instrumento_codigo, "
            "instrumento_versao, pontuacao, classificacao) VALUES ('a-356', 'r-354', 'i-354', 'Katz', 'calculado', "
            "'katz', '1', 6, 'Independente')"))
    asyncio.run(_connection(migration_db, verify))


def test_044_downgrade_recusa_calculado_e_reaplica(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)
    _migrate(migration_db, ANTES, "downgrade")

    async def sem_colunas(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert (await connection.execute(text("SELECT pontuacao FROM avaliacoes WHERE id = 'a-354'"))).scalar_one() == 3
        with pytest.raises((DBAPIError,)):
            async with connection.begin_nested():
                await connection.execute(text("SELECT escore_origem FROM avaliacoes"))
    asyncio.run(_connection(migration_db, sem_colunas))

    _migrate(migration_db, HEAD)

    async def calculada(connection):
        await connection.execute(text(
            "INSERT INTO avaliacoes (id, residente_id, ilpi_id, tipo, escore_origem, instrumento_codigo, "
            "instrumento_versao, pontuacao, classificacao) VALUES ('a-357', 'r-354', 'i-354', 'Katz', 'calculado', "
            "'katz', '1', 6, 'Independente')"))
    asyncio.run(_connection(migration_db, calculada))
    resultado = _migrate(migration_db, ANTES, "downgrade", success=False)
    assert "044 recusa downgrade" in resultado.stdout + resultado.stderr
