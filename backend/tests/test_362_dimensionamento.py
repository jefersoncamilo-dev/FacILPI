"""#362 (Sprint 3, Issue B): dimensionamento por grau de dependencia e turno.

1. Calculo: residentes Ativo por grau ativo (vencido conta; sem grau fica fora
   e deixa o resultado parcial); escala prevista do turno, um por funcionario,
   so categorias do requisito; ausente/cancelada nao contam; substituicao conta;
   turno que cruza a meia-noite; escala sem turno informada; fracao exata.
2. Regra: versao nova substitui a ativa; historico preservado; autor da sessao;
   auditoria; turno de outra ILPI recusado; payload invalido 422; RBAC.
3. Chaves da 046 nos templates (enfermagem, RT, ilpi_admin; gerenciar so RT).
4. Alerta ``escala_insuficiente``: gate, some quando a escala cobre, expira
   (nao "resolve") quando o turno acaba; fora da passagem.
5. Categoria do funcionario (tabela propria): definida, limpa, auditada, lista
   fechada, RBAC e isolamento por ILPI.
6. Migration 046: up/down, CHECK da categoria, downgrade recusa com regra.

Valores das regras aqui sao SINTETICOS: nao representam a RDC 502.
Somente bancos descartaveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from .banco_modelo import migrar_de_modelo
from .revisoes import ESQUEMA_DOS_MODELOS
from .test_alertas_gestor import _alertas, _gestor, _por_regra, _residente
from .test_d2_rotina import _create_ilpi_user, _headers, _new_id, _new_institution
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _connection, _migrate, _ref, _url
from src.application import alertas, passagem
from src.application.dimensionamento import janela_do_turno, necessario
from src.infrastructure import models as m

ANTES = "045_leito_higienizacao"
HEAD = "046_dimensionamento"
FUSO = ZoneInfo("America/Sao_Paulo")
LER = {"dimensionamento:ler"}
GERENCIAR = {"dimensionamento:ler", "dimensionamento:gerenciar"}
URL_DIA = "/api/escala/dimensionamento"
URL_REGRAS = "/api/dimensionamento/regras"
DIA = date(2031, 3, 10)
UM_POR_UM = {"Grau I": 1, "Grau II": 1, "Grau III": 1}


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def api_db(request, tmp_path):
    ref = _ref(request, tmp_path)
    migrar_de_modelo(_url(ref), ESQUEMA_DOS_MODELOS)
    return ref


@pytest.fixture(params=["sqlite"] + (["postgresql"] if os.getenv("D3_TEST_POSTGRES_URL") else []))
def migration_db(request, tmp_path):
    return _ref(request, tmp_path)


def _run(ref, operation):
    asyncio.run(_client(ref, operation))


def _local(dia: date, hora: int, minuto: int = 0) -> datetime:
    return datetime.combine(dia, time(hora, minuto), tzinfo=FUSO).astimezone(timezone.utc)


async def _turno(db, ilpi_id, nome, inicio, fim, situacao="ativo"):
    t = m.Turno(id=_new_id(), ilpi_id=ilpi_id, nome=nome, hora_inicio=inicio, hora_fim=fim, situacao=situacao)
    db.add(t)
    await db.flush()
    return t


async def _turno_em_curso(db, ilpi_id, nome="Turno em curso"):
    """Turno de até 3 h em volta de agora (fuso da ILPI), dentro do dia de hoje.

    #419: perto da meia-noite um turno que atravessa a virada tem duas ocorrências
    não encerradas (a de ontem, em curso, e a de hoje, que começa à noite), e a
    Central avisa das duas. Aqui o teste quer só o turno em curso: o período é
    cortado em 00:00 e termina no máximo à meia-noite seguinte ("00:00").
    """
    agora = datetime.now(FUSO)
    hoje = agora.replace(hour=0, minute=0, second=0, microsecond=0)
    inicio = max(agora - timedelta(hours=1), hoje)
    fim = min(agora + timedelta(hours=2), hoje + timedelta(days=1))
    t = await _turno(db, ilpi_id, nome, inicio.strftime("%H:%M"), fim.strftime("%H:%M"))
    await db.commit()
    return t


async def _regra_minima(db, ilpi_id, autor_id, turno_ids, categorias=("cuidador",), minimo=1):
    regra = m.RegraDimensionamento(
        id=_new_id(), ilpi_id=ilpi_id, versao=1, situacao="ativa",
        regra={"requisitos": [{"nome": "Cuidado direto", "categorias": list(categorias), "turno_ids": list(turno_ids),
                               "residentes_por_profissional": dict(UM_POR_UM), "minimo": minimo}]},
        referencia_normativa="Valores sinteticos de teste", justificativa="Teste automatizado", criado_por=autor_id)
    db.add(regra)
    await db.commit()
    return regra


async def _funcionario(db, ilpi_id, nome, categoria=None):
    f = m.Funcionario(id=_new_id(), ilpi_id=ilpi_id, nome=nome, situacao="ativo")
    db.add(f)
    await db.flush()
    if categoria:
        autor = (await db.scalars(select(m.User.id).limit(1))).first()
        db.add(m.FuncionarioCategoria(funcionario_id=f.id, ilpi_id=ilpi_id, categoria=categoria, atualizado_por=autor))
        await db.flush()
    return f


async def _escala(db, ilpi_id, autor_id, func, turno, inicio, fim, **kw):
    e = m.Escala(id=_new_id(), ilpi_id=ilpi_id, funcionario_id=func.id, turno_id=turno.id if turno else None,
                 inicio_previsto=inicio, fim_previsto=fim, criado_por=autor_id, **kw)
    db.add(e)
    await db.flush()
    return e


async def _grau(db, ilpi_id, residente, classificacao, autor_id, validade=None):
    db.add(m.GrauDependencia(id=_new_id(), ilpi_id=ilpi_id, residente_id=residente.id, classificacao=classificacao,
                             origem="manual", justificativa="Teste", confirmado_por=autor_id, validade=validade))
    await db.flush()


def _payload(turno_ids, **extra):
    corpo = {"requisitos": [{"nome": "Cuidado direto", "categorias": ["cuidador"], "turno_ids": turno_ids,
                             "residentes_por_profissional": dict(UM_POR_UM), "minimo": 1}],
             "referencia_normativa": "Valores sinteticos de teste", "justificativa": "Teste automatizado"}
    corpo.update(extra)
    return corpo


# ------------------------------------------------------------------ unidades ----

def test_necessario_fracao_exata_e_minimo():
    req = {"residentes_por_profissional": {"Grau I": 4, "Grau II": 2, "Grau III": 1}, "minimo": 1}
    assert necessario(req, {"Grau I": 3, "Grau II": 3, "Grau III": 1}) == 4  # 0,75 + 1,5 + 1 = 3,25
    assert necessario(req, {"Grau I": 4, "Grau II": 2, "Grau III": 0}) == 2  # exato, sem arredondar para cima
    assert necessario({**req, "minimo": 3}, {"Grau I": 0, "Grau II": 0, "Grau III": 0}) == 3


def test_janela_do_turno_cruza_meia_noite():
    noturno = m.Turno(hora_inicio="19:00", hora_fim="07:00")
    assert janela_do_turno(noturno, DIA, FUSO) == (_local(DIA, 19), _local(DIA + timedelta(days=1), 7))
    diurno = m.Turno(hora_inicio="07:00", hora_fim="19:00")
    assert janela_do_turno(diurno, DIA, FUSO) == (_local(DIA, 7), _local(DIA, 19))


def test_regra_no_contrato_e_fora_da_passagem():
    assert alertas.NATUREZA["escala_insuficiente"] == "alerta"
    assert alertas.ORIGEM_DA_REGRA["escala_insuficiente"] == {"dimensionamento:ler"}
    assert "escala_insuficiente" in passagem.REGRAS_FORA_DA_PASSAGEM


# ------------------------------------------------------------------- calculo ----

def test_calculo_por_turno_grau_categoria_e_escala(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI 362", permissions=LER)
        g = gestor.id
        for nome, grau in (("I1", "Grau I"), ("I2", "Grau I"), ("I3", "Grau I"), ("II1", "Grau II"),
                           ("II2", "Grau II"), ("III1", "Grau III")):
            await _grau(db, ilpi.id, await _residente(db, ilpi.id, f"Residente {nome}"), grau, g)
        vencido = await _residente(db, ilpi.id, "Residente vencido")
        await _grau(db, ilpi.id, vencido, "Grau II", g, validade=date(2020, 1, 1))
        await _residente(db, ilpi.id, "Residente sem grau")
        admissao = await _residente(db, ilpi.id, "Em admissao", situacao="Em admissao")
        await _grau(db, ilpi.id, admissao, "Grau III", g)

        diurno = await _turno(db, ilpi.id, "Diurno", "07:00", "19:00")
        noturno = await _turno(db, ilpi.id, "Noturno", "19:00", "07:00")
        inativo = await _turno(db, ilpi.id, "Antigo", "13:00", "19:00", situacao="inativo")
        d0, d1 = _local(DIA, 7), _local(DIA, 19)
        n1 = _local(DIA + timedelta(days=1), 7)
        cuid_a = await _funcionario(db, ilpi.id, "A", "cuidador")
        tec_b = await _funcionario(db, ilpi.id, "B", "tecnico_enfermagem")
        cuid_c = await _funcionario(db, ilpi.id, "C", "cuidador")
        sem_d = await _funcionario(db, ilpi.id, "D")
        enf_e = await _funcionario(db, ilpi.id, "E", "enfermeiro")
        cuid_f = await _funcionario(db, ilpi.id, "F", "cuidador")
        cuid_g = await _funcionario(db, ilpi.id, "G", "cuidador")
        cuid_h = await _funcionario(db, ilpi.id, "H", "cuidador")
        cuid_i = await _funcionario(db, ilpi.id, "I", "cuidador")
        cuid_j = await _funcionario(db, ilpi.id, "J", "cuidador")
        cuid_k = await _funcionario(db, ilpi.id, "K", "cuidador")
        for f in (cuid_a, tec_b, cuid_c, sem_d, enf_e):
            await _escala(db, ilpi.id, g, f, diurno, d0, d1)
        # Meio turno do mesmo funcionario C: conta uma vez.
        await _escala(db, ilpi.id, g, cuid_c, diurno, d0, _local(DIA, 12))
        await _escala(db, ilpi.id, g, cuid_f, diurno, d0, d1, situacao="ausente", motivo="Falta")
        await _escala(db, ilpi.id, g, cuid_g, diurno, d0, d1, situacao="cancelada", motivo="Troca")
        original = await _escala(db, ilpi.id, g, cuid_h, diurno, d0, d1, situacao="ausente", motivo="Atestado")
        await _escala(db, ilpi.id, g, cuid_i, diurno, d0, d1, tipo="substituicao", substitui_escala_id=original.id)
        await _escala(db, ilpi.id, g, cuid_j, noturno, d1, n1)
        await _escala(db, ilpi.id, g, cuid_k, None, d0, d1)
        # Escala do noturno do dia anterior nao entra no noturno de DIA.
        await _escala(db, ilpi.id, g, cuid_k, noturno, _local(DIA - timedelta(days=1), 19), d0)
        db.add(m.RegraDimensionamento(
            id=_new_id(), ilpi_id=ilpi.id, versao=1, situacao="ativa", criado_por=g,
            referencia_normativa="Valores sinteticos", justificativa="Teste",
            regra={"requisitos": [
                {"nome": "Cuidado direto", "categorias": ["cuidador", "tecnico_enfermagem"],
                 "turno_ids": [diurno.id, noturno.id, inativo.id],
                 "residentes_por_profissional": {"Grau I": 4, "Grau II": 2, "Grau III": 1}, "minimo": 1},
                {"nome": "Enfermeiro", "categorias": ["enfermeiro"], "turno_ids": [diurno.id],
                 "residentes_por_profissional": {"Grau I": 100, "Grau II": 100, "Grau III": 100}, "minimo": 1},
            ]}))
        await db.commit()

        r = await client.get(URL_DIA, headers=h, params={"data": DIA.isoformat()})
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["configurado"] is True and corpo["regra_versao"] == 1 and corpo["parcial"] is True
        assert corpo["residentes"] == {"ativos": 8, "por_grau": {"Grau I": 3, "Grau II": 3, "Grau III": 1},
                                       "sem_grau": 1, "graus_vencidos": 1}
        assert corpo["escalas_sem_turno"] == 1 and corpo["turnos_inativos"] == 1
        itens = {(i["turno_nome"], i["requisito"]): i for i in corpo["itens"]}
        assert set(itens) == {("Diurno", "Cuidado direto"), ("Noturno", "Cuidado direto"), ("Diurno", "Enfermeiro")}
        dia_cuid = itens[("Diurno", "Cuidado direto")]
        # A, B, C (uma vez) e I (substituta); F ausente, G cancelada, H substituida, D sem categoria.
        assert (dia_cuid["necessario"], dia_cuid["escalados"], dia_cuid["sem_categoria"]) == (4, 4, 1)
        assert dia_cuid["situacao"] == "suficiente" and dia_cuid["faltam"] == 0
        noite = itens[("Noturno", "Cuidado direto")]
        assert (noite["necessario"], noite["escalados"], noite["faltam"], noite["situacao"]) == (4, 1, 3, "insuficiente")
        assert noite["inicio"].startswith("2031-03-10T22:00") and noite["fim"].startswith("2031-03-11T10:00")
        enf = itens[("Diurno", "Enfermeiro")]
        assert (enf["necessario"], enf["escalados"], enf["situacao"]) == (1, 1, "suficiente")
        assert enf["presentes"] is None  # turno fora de agora: sem plantao real
    _run(api_db, op)


# --------------------------------------------------------------------- regra ----

def test_regra_versiona_audita_e_recusa_turno_alheio(api_db):
    async def op(client, db):
        ilpi, rt, h = await _gestor(db, "ILPI regra", permissions=GERENCIAR)
        _, _, h_ler = await _gestor(db, "ILPI leitora", permissions=LER)
        leitor_mesma = await _create_ilpi_user(db, ilpi, permissions=LER, profile_key="leitor")
        sem = await _create_ilpi_user(db, ilpi, permissions={"escala:ler"}, profile_key="sem_dim")
        outra, _, h_outra = await _gestor(db, "ILPI vizinha", permissions=GERENCIAR)
        turno = await _turno(db, ilpi.id, "Diurno", "07:00", "19:00")
        alheio = await _turno(db, outra.id, "Diurno", "07:00", "19:00")
        await db.commit()
        h_leitor, h_sem = _headers(leitor_mesma, ilpi_id=ilpi.id), _headers(sem, ilpi_id=ilpi.id)

        r = await client.get(URL_DIA, headers=h, params={"data": DIA.isoformat()})
        assert r.status_code == 200 and r.json()["configurado"] is False and r.json()["itens"] == []

        assert (await client.post(URL_REGRAS, headers=h, json=_payload([alheio.id]))).json()["detail"]["code"] \
            == "DIMENSIONAMENTO_TURNO_INVALIDO"
        assert (await client.post(URL_REGRAS, headers=h, json=_payload([_new_id()]))).status_code == 422
        invalido = _payload([turno.id])
        del invalido["requisitos"][0]["residentes_por_profissional"]["Grau III"]
        assert (await client.post(URL_REGRAS, headers=h, json=invalido)).status_code == 422
        assert (await client.post(URL_REGRAS, headers=h, json=_payload([turno.id], ilpi_id=outra.id))).status_code == 422
        assert (await client.post(URL_REGRAS, headers=h, json=_payload([turno.id], referencia_normativa="  "))).status_code == 422
        nao_assist = _payload([turno.id])
        nao_assist["requisitos"][0]["categorias"] = ["nao_assistencial"]
        assert (await client.post(URL_REGRAS, headers=h, json=nao_assist)).status_code == 422

        assert (await client.post(URL_REGRAS, headers=h_leitor, json=_payload([turno.id]))).status_code == 403
        assert (await client.get(URL_REGRAS, headers=h_sem)).status_code == 403
        assert (await client.get(URL_DIA, headers=h_sem)).status_code == 403

        v1 = await client.post(URL_REGRAS, headers=h, json=_payload([turno.id]))
        assert v1.status_code == 201, v1.text
        assert v1.json()["versao"] == 1 and v1.json()["criado_por"] == rt.id and v1.json()["situacao"] == "ativa"
        v2 = await client.post(URL_REGRAS, headers=h, json=_payload([turno.id], justificativa="Revisao do RT"))
        assert v2.status_code == 201, v2.text
        lista = (await client.get(URL_REGRAS, headers=h_leitor)).json()
        assert [(x["versao"], x["situacao"]) for x in lista] == [(2, "ativa"), (1, "substituida")]
        assert lista[1]["substituida_em"] is not None and lista[0]["justificativa"] == "Revisao do RT"

        auditoria = (await db.execute(select(m.Auditoria).where(
            m.Auditoria.acao == "dimensionamento.regra_gravada", m.Auditoria.ilpi_id == ilpi.id))).scalars().all()
        assert len(auditoria) == 2 and {a.usuario_id for a in auditoria} == {rt.id}

        # Outra ILPI: nao ve as versoes desta.
        assert (await client.get(URL_REGRAS, headers=h_outra)).json() == []
        assert (await client.get(URL_REGRAS, headers=h_ler)).json() == []
    _run(api_db, op)


def test_chaves_da_046_nos_templates(api_db):
    async def op(client, db):
        linhas = (await db.execute(text(
            "SELECT perf.chave, p.chave FROM permissoes p JOIN perfil_permissoes pp ON pp.permissao_id = p.id "
            "JOIN perfis perf ON perf.id = pp.perfil_id WHERE perf.ilpi_id IS NULL AND p.modulo = 'dimensionamento'"
        ))).all()
        # 047 (#367, R2): o Gestor/Administrador recebe toda chave concedivel, inclusive gerenciar.
        assert set(linhas) == {("enfermagem", "dimensionamento:ler"), ("responsavel_tecnico", "dimensionamento:ler"),
                               ("ilpi_admin", "dimensionamento:ler"), ("ilpi_admin", "dimensionamento:gerenciar"),
                               ("responsavel_tecnico", "dimensionamento:gerenciar")}
    _run(api_db, op)


# -------------------------------------------------------------------- alerta ----

def test_alerta_escala_insuficiente_gate_resolucao_e_expiracao(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI alerta", permissions=LER | {"alertas:ler", "alertas:assumir"})
        _, _, h_sem = await _gestor(db, "ILPI sem dim", permissions={"alertas:ler"})
        sem_dim = await _create_ilpi_user(db, ilpi, permissions={"alertas:ler", "escala:ler"}, profile_key="sem_dim")
        await db.commit()
        turno = await _turno_em_curso(db, ilpi.id)
        # Sem regra: nada.
        assert _por_regra(await _alertas(client, h), "escala_insuficiente") == []
        await _regra_minima(db, ilpi.id, gestor.id, [turno.id])

        itens = _por_regra(await _alertas(client, h), "escala_insuficiente")
        assert len(itens) == 1
        item = itens[0]
        assert (item["gravidade"], item["natureza"], item["categoria"]) == ("critico", "alerta", "ocupacao_equipe")
        assert item["residente_id"] is None and item["referencia_id"] == turno.id
        assert item["detalhe"] == "Cuidado direto: necessário 1, escalado 0."
        assert item["prazo"] is not None and item["desde"] is not None
        assert _por_regra(await _alertas(client, _headers(sem_dim, ilpi_id=ilpi.id)), "escala_insuficiente") == []
        assert _por_regra(await _alertas(client, h_sem), "escala_insuficiente") == []

        # Estado aberto de um turno que ja acabou (dois dias atras): expira, nao "resolve".
        hoje = datetime.now(FUSO).date()
        vencido_id = f"escala_insuficiente:{(hoje - timedelta(days=2)).isoformat()}:{turno.id}:0"
        db.add(m.AlertaEstado(id=_new_id(), ilpi_id=ilpi.id, alerta_id=vencido_id, regra="escala_insuficiente",
                              referencia_id=turno.id, situacao="assumido", assumido_por=gestor.id,
                              assumido_em=datetime.now(timezone.utc) - timedelta(days=2)))
        await db.commit()
        assert (await client.post("/api/central-alertas/assumir", headers=h, json={"alerta_id": item["id"]})).status_code == 200

        # Escala cobre o turno: o alerta some e o estado aberto e resolvido pela fonte.
        inicio = datetime.fromisoformat(item["desde"].replace("Z", "+00:00"))
        fim = datetime.fromisoformat(item["prazo"].replace("Z", "+00:00"))
        cuidador = await _funcionario(db, ilpi.id, "Cuidadora escalada", "cuidador")
        await _escala(db, ilpi.id, gestor.id, cuidador, turno, inicio, fim)
        await db.commit()
        assert _por_regra(await _alertas(client, h), "escala_insuficiente") == []

        estados = {e.alerta_id: (e.situacao, e.encerramento) for e in (await db.execute(
            select(m.AlertaEstado).where(m.AlertaEstado.ilpi_id == ilpi.id)
            .execution_options(populate_existing=True))).scalars().all()}
        assert estados[vencido_id] == ("expirado", "janela")
        assert estados[item["id"]] == ("resolvido", "fonte")
    _run(api_db, op)


# ---------------------------------------------------------------- categoria ----

def test_categoria_do_funcionario_definida_auditada_e_isolada(api_db):
    async def op(client, db):
        ilpi, gestor, h = await _gestor(db, "ILPI equipe", permissions={"funcionarios:ler", "funcionarios:atualizar"})
        leitor = await _create_ilpi_user(db, ilpi, permissions={"funcionarios:ler"}, profile_key="leitor_func")
        outra, _, h_outra = await _gestor(db, "ILPI vizinha", permissions={"funcionarios:ler", "funcionarios:atualizar"})
        func = await _funcionario(db, ilpi.id, "Maria Cuidadora")
        await db.commit()
        url = f"/api/dimensionamento/categorias/{func.id}"
        h_leitor = _headers(leitor, ilpi_id=ilpi.id)

        r = await client.put(url, headers=h, json={"categoria": "cuidador"})
        assert r.status_code == 200, r.text
        assert r.json()["categoria"] == "cuidador" and r.json()["atualizado_por"] == gestor.id
        assert (await client.put(url, headers=h, json={"categoria": "medico"})).status_code == 422
        assert (await client.put(url, headers=h, json={"categoria": "cuidador", "ilpi_id": outra.id})).status_code == 422
        assert (await client.put(url, headers=h_leitor, json={"categoria": "enfermeiro"})).status_code == 403
        assert (await client.put(url, headers=h_outra, json={"categoria": "enfermeiro"})).status_code == 404
        assert (await client.put(f"/api/dimensionamento/categorias/{_new_id()}", headers=h,
                                 json={"categoria": "enfermeiro"})).status_code == 404

        lista = (await client.get("/api/dimensionamento/categorias", headers=h_leitor)).json()
        assert [(x["funcionario_nome"], x["categoria"]) for x in lista if x["funcionario_id"] == func.id]             == [("Maria Cuidadora", "cuidador")]
        assert all(x["funcionario_id"] != func.id for x in (await client.get(
            "/api/dimensionamento/categorias", headers=h_outra)).json())

        r = await client.put(url, headers=h, json={"categoria": None})
        assert r.status_code == 200 and r.json()["categoria"] is None
        auditoria = (await db.execute(select(m.Auditoria).where(
            m.Auditoria.acao == "funcionario.categoria_assistencial", m.Auditoria.registro_id == func.id)
            .order_by(m.Auditoria.id))).scalars().all()
        valores = [tuple((json.loads(v) if isinstance(v, str) else v)["categoria_assistencial"]
                         for v in (a.valores_anteriores, a.valores_posteriores)) for a in auditoria]
        assert sorted(valores, key=str) == sorted([(None, "cuidador"), ("cuidador", None)], key=str)
        assert {a.usuario_id for a in auditoria} == {gestor.id}
    _run(api_db, op)


# ----------------------------------------------------------------- migration ----

async def _seed(connection):
    await connection.execute(text("INSERT INTO instituicoes (id, razao_social) VALUES ('i-362', 'ILPI 362')"))
    await connection.execute(text("INSERT INTO funcionarios (id, ilpi_id, nome, situacao) VALUES ('f-362', 'i-362', 'F', 'ativo')"))
    await connection.execute(text(
        "INSERT INTO users (id, nome, email, password_hash, ativo) VALUES ('u-362', 'U', 'u362@example.com', 'x', true)"))


def test_046_up_down_check_e_recusa(migration_db):
    _migrate(migration_db, ANTES)
    asyncio.run(_connection(migration_db, _seed))
    _migrate(migration_db, HEAD)

    async def depois(connection):
        categoria = ("INSERT INTO funcionario_categorias (funcionario_id, ilpi_id, categoria, atualizado_por) "
                     "VALUES ('f-362', 'i-362', :c, 'u-362')")
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text(categoria), {"c": "medico"})
        await connection.execute(text(categoria), {"c": "cuidador"})
        # Duas versoes ativas na mesma ILPI: recusado.
        insere = ("INSERT INTO regras_dimensionamento (id, ilpi_id, versao, situacao, regra, referencia_normativa, "
                  "justificativa, criado_por) VALUES (:id, 'i-362', :v, 'ativa', '{}', 'ref', 'just', 'u-362')")
        await connection.execute(text(insere), {"id": "r1", "v": 1})
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text(insere), {"id": "r2", "v": 2})
        # Substituida exige data.
        with pytest.raises((IntegrityError, DBAPIError)):
            async with connection.begin_nested():
                await connection.execute(text("UPDATE regras_dimensionamento SET situacao = 'substituida' WHERE id = 'r1'"))
    asyncio.run(_connection(migration_db, depois))

    resultado = _migrate(migration_db, ANTES, "downgrade", success=False)
    assert "046 recusa downgrade" in resultado.stdout + resultado.stderr

    async def limpa(connection):
        await connection.execute(text("DELETE FROM regras_dimensionamento"))
        await connection.execute(text("DELETE FROM funcionario_categorias"))
    asyncio.run(_connection(migration_db, limpa))
    _migrate(migration_db, ANTES, "downgrade")

    async def voltou(connection):
        assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == ANTES
        assert (await connection.execute(text(
            "SELECT count(*) FROM permissoes WHERE modulo = 'dimensionamento'"))).scalar_one() == 0
        assert (await connection.execute(text("SELECT nome FROM funcionarios WHERE id = 'f-362'"))).scalar_one() == "F"
    asyncio.run(_connection(migration_db, voltou))
    _migrate(migration_db, HEAD)
