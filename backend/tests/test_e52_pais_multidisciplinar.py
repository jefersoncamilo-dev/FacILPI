"""Pós-QA E5.2: PAIS multidisciplinar e programação de uma vez.

Aceite (P24, padrão "proposta com aceite da RT"): a Fisio propõe uma meta no
PAIS e ela só entra no plano quando a RT aceita; a recusa exige motivo. O
Gestor não propõe (ato clínico, E2.4). A vigência permite programar todas as
intervenções de uma vez, tudo ou nada, com as mesmas regras da programação avulsa.
"""
import asyncio

from sqlalchemy import select

from src.application.security import vedada_ao_perfil
from src.infrastructure import models as m
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d2_rotina import (  # noqa: F401
    D2_ALL, PAIS6, _code, _create_funcionario, _create_ilpi_user, _create_residente, _headers,
    _headers_aprovador, _new_institution, _prog_payload, _setup_pais_vigente, _with_client, rotina_db,
)

URL = "/api/pais-propostas/"
LOTE = "/api/programacoes-cuidado/lote"
PROPOR = {"residentes:ler", "planos_cuidados:ler", "planos_cuidados:propor"}


async def _plano_em_elaboracao(client, h, residente_id):
    r = await client.post("/api/planos-cuidados/", json={"residente_id": residente_id, "data_inicial": "2026-09-01"}, headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert (await client.patch(f"/api/planos-cuidados/{pid}", json={"situacao": "em_elaboracao"}, headers=h)).status_code == 200
    return pid


def test_matriz_gestor_e_administrativo_nao_propoem():
    for perfil in ("fisioterapeuta", "nutricionista", "psicologo", "assistente_social"):
        assert not vedada_ao_perfil(perfil, "planos_cuidados:propor"), perfil
    for perfil in ("ilpi_admin", "administrativo"):
        assert vedada_ao_perfil(perfil, "planos_cuidados:propor"), perfil


def test_fisio_propoe_meta_e_so_entra_no_plano_com_aceite_da_rt(rotina_db):
    async def op(client, db):
        ilpi = _new_institution()
        rt = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | {"residentes:ler"}, profile_key="responsavel_tecnico")
        fisio = await _create_ilpi_user(db, ilpi, permissions=PROPOR, profile_key="fisioterapeuta")
        gestor = await _create_ilpi_user(db, ilpi, permissions=PROPOR | PAIS6, profile_key="ilpi_admin")
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h_rt, h_fisio = _headers(rt, ilpi_id=ilpi.id), _headers(fisio, ilpi_id=ilpi.id)
        pid = await _plano_em_elaboracao(client, h_rt, res.id)

        # Autoria vem da sessão: o corpo não escolhe o autor.
        assert (await client.post(URL, headers=h_fisio, json={"residente_id": res.id, "tipo": "meta", "descricao": "x",
                                                              "autor_nome": "Outra"})).status_code == 422
        # Campo de intervenção não entra na meta.
        assert (await client.post(URL, headers=h_fisio, json={"residente_id": res.id, "tipo": "meta", "descricao": "x",
                                                              "horario": "08:00"})).status_code == 422
        r = await client.post(URL, headers=h_fisio, json={
            "residente_id": res.id, "tipo": "meta", "descricao": "Caminhar 50 m com andador",
            "indicador": "TUG", "valor_esperado": "Sem ajuda de terceiros", "justificativa": "Avaliação de 11/12"})
        assert r.status_code == 201, r.text
        proposta = r.json()
        assert proposta["situacao"] == "pendente" and proposta["autor_nome"] == fisio.nome
        assert proposta["autor_perfil"]

        # A proposta não muda o plano.
        plano = (await client.get(f"/api/planos-cuidados/{pid}", headers=h_rt)).json()
        assert plano["metas"] == []

        # Fisio não decide; o Gestor não propõe nem decide (ato clínico vetado).
        assert (await client.post(f"{URL}{proposta['id']}/aceitar", headers=h_fisio)).status_code == 403
        h_gestor = _headers(gestor, ilpi_id=ilpi.id)
        assert (await client.post(URL, headers=h_gestor, json={"residente_id": res.id, "tipo": "meta", "descricao": "x"})).status_code == 403
        assert (await client.post(f"{URL}{proposta['id']}/aceitar", headers=h_gestor)).status_code == 403

        r = await client.post(f"{URL}{proposta['id']}/aceitar", headers=h_rt)
        assert r.status_code == 200, r.text
        aceita = r.json()
        assert aceita["situacao"] == "aceita" and aceita["plano_destino_id"] == pid and aceita["decidido_por_nome"] == rt.nome
        plano = (await client.get(f"/api/planos-cuidados/{pid}", headers=h_rt)).json()
        assert [(x["id"], x["descricao"], x["indicador"]) for x in plano["metas"]] == [
            (aceita["item_id"], "Caminhar 50 m com andador", "TUG")]

        # Decisão é uma só.
        repetida = await client.post(f"{URL}{proposta['id']}/recusar", headers=h_rt, json={"motivo": "x"})
        assert repetida.status_code == 409, repetida.text

        # Recusa exige motivo e não toca o plano.
        r = await client.post(URL, headers=h_fisio, json={"residente_id": res.id, "tipo": "intervencao",
                                                          "descricao": "Treino de marcha", "frequencia": "diaria", "horario": "10:00"})
        assert r.status_code == 201, r.text
        outra = r.json()["id"]
        assert (await client.post(f"{URL}{outra}/recusar", headers=h_rt, json={"motivo": "  "})).status_code == 422
        r = await client.post(f"{URL}{outra}/recusar", headers=h_rt, json={"motivo": "Já previsto na meta de mobilidade"})
        assert r.status_code == 200 and r.json()["situacao"] == "recusada", r.text
        plano = (await client.get(f"/api/planos-cuidados/{pid}", headers=h_rt)).json()
        assert plano["intervencoes"] == []

        lista = (await client.get(URL, headers=h_fisio, params={"residente_id": res.id})).json()
        assert {x["situacao"] for x in lista} == {"aceita", "recusada"}
        trilha = (await db.scalars(select(m.Auditoria.acao).where(m.Auditoria.entidade == "pais_propostas"))).all()
        assert {"pais_propostas.propor", "pais_propostas.aceitar", "pais_propostas.recusar"} <= set(trilha)

        # Outra ILPI: 404, sem revelar existência.
        ilpi2 = _new_institution()
        rt2 = await _create_ilpi_user(db, ilpi2, permissions=PAIS6 | {"residentes:ler"}, profile_key="responsavel_tecnico")
        await db.commit()
        h_rt2 = _headers(rt2, ilpi_id=ilpi2.id)
        assert (await client.get(URL, headers=h_rt2, params={"residente_id": res.id})).status_code == 404
        assert (await client.post(f"{URL}{outra}/recusar", headers=h_rt2, json={"motivo": "x"})).status_code == 404
    asyncio.run(_with_client(rotina_db, op))


def test_plano_vigente_nao_muda_sozinho_aceite_pede_nova_versao(rotina_db):
    async def op(client, db):
        ilpi = _new_institution()
        rt = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | D2_ALL | {"residentes:ler"}, profile_key="responsavel_tecnico")
        nutri = await _create_ilpi_user(db, ilpi, permissions=PROPOR, profile_key="nutricionista")
        rev = await _create_funcionario(db, ilpi)
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h_rt = _headers(rt, ilpi_id=ilpi.id)
        pid, _ = await _setup_pais_vigente(client, h_rt, res.id, rev.id, headers_aprovador=await _headers_aprovador(db, ilpi.id, rt))
        r = await client.post(URL, headers=_headers(nutri, ilpi_id=ilpi.id), json={
            "residente_id": res.id, "tipo": "intervencao", "descricao": "Oferecer lanche às 15h", "horario": "15:00"})
        assert r.status_code == 201, r.text
        proposta = r.json()["id"]

        r = await client.post(f"{URL}{proposta}/aceitar", headers=h_rt)
        assert r.status_code == 409 and _code(r) == "SEM_PAIS_EM_ELABORACAO", r.text
        assert len((await client.get(f"/api/planos-cuidados/{pid}", headers=h_rt)).json()["intervencoes"]) == 1

        # Nova versão em rascunho: o aceite entra nela, e a vigente segue igual.
        nova = (await client.post(f"/api/planos-cuidados/{pid}/nova-versao", headers=h_rt, json={"motivo": "Nutrição"})).json()["id"]
        r = await client.post(f"{URL}{proposta}/aceitar", headers=h_rt)
        assert r.status_code == 200 and r.json()["plano_destino_id"] == nova, r.text
        assert sorted(i["descricao"] for i in (await client.get(f"/api/planos-cuidados/{nova}", headers=h_rt)).json()["intervencoes"]) == [
            "Banho assistido", "Oferecer lanche às 15h"]
        assert len((await client.get(f"/api/planos-cuidados/{pid}", headers=h_rt)).json()["intervencoes"]) == 1
    asyncio.run(_with_client(rotina_db, op))


def test_programar_todas_de_uma_vez_e_tudo_ou_nada(rotina_db):
    async def op(client, db):
        ilpi = _new_institution()
        user = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | D2_ALL)
        rev = await _create_funcionario(db, ilpi)
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        h = _headers(user, ilpi_id=ilpi.id)
        pid, banho = await _setup_pais_vigente(client, h, res.id, rev.id, headers_aprovador=await _headers_aprovador(db, ilpi.id, user))
        # Segunda intervenção, numa versão nova que entra em vigência.
        nova = (await client.post(f"/api/planos-cuidados/{pid}/nova-versao", headers=h, json={"motivo": "Lote"})).json()
        assert (await client.patch(f"/api/planos-cuidados/{nova['id']}", json={"situacao": "em_elaboracao"}, headers=h)).status_code == 200
        r = await client.post(f"/api/planos-cuidados/{nova['id']}/intervencoes", json={"descricao": "Hidratação"}, headers=h)
        assert r.status_code == 201, r.text
        assert (await client.post(f"/api/planos-cuidados/{pid}/encerrar", headers=h,
                                  json={"motivo": "Nova versão", "funcionario_id": rev.id})).status_code == 200
        assert (await client.post(f"/api/planos-cuidados/{nova['id']}/revisar", headers=h)).status_code == 200
        assert (await client.post(f"/api/planos-cuidados/{nova['id']}/aprovar", headers=await _headers_aprovador(db, ilpi.id, user))).status_code == 200
        assert (await client.post(f"/api/planos-cuidados/{nova['id']}/ativar", headers=h)).status_code == 200
        plano = (await client.get(f"/api/planos-cuidados/{nova['id']}", headers=h)).json()
        ids = {i["descricao"]: i["id"] for i in plano["intervencoes"]}
        assert set(ids) == {"Banho assistido", "Hidratação"}
        pid = nova["id"]

        # Lote inválido: mesma intervenção duas vezes, ou planos diferentes.
        dup = [_prog_payload(pid, ids["Banho assistido"]), _prog_payload(pid, ids["Banho assistido"]) | {"horarios": ["12:00"]}]
        assert (await client.post(LOTE, headers=h, json={"itens": dup})).status_code == 422
        assert (await client.post(LOTE, headers=h, json={"itens": []})).status_code == 422

        # Um item com horário já programado derruba o lote inteiro (nada gravado).
        assert (await client.post("/api/programacoes-cuidado/", headers=h,
                                  json=_prog_payload(pid, ids["Hidratação"]) | {"horarios": ["10:00"]})).status_code == 201
        conflito = [_prog_payload(pid, ids["Banho assistido"]), _prog_payload(pid, ids["Hidratação"]) | {"horarios": ["10:00"]}]
        r = await client.post(LOTE, headers=h, json={"itens": conflito})
        assert r.status_code == 409 and _code(r) == "HORARIO_JA_PROGRAMADO", r.text
        progs = (await client.get("/api/programacoes-cuidado/", headers=h, params={"plano_id": pid})).json()
        assert [p["intervencao_id"] for p in progs] == [ids["Hidratação"]]

        ok = [_prog_payload(pid, ids["Banho assistido"]), _prog_payload(pid, ids["Hidratação"]) | {"horarios": ["16:00"]}]
        r = await client.post(LOTE, headers=h, json={"itens": ok})
        assert r.status_code == 201, r.text
        assert sorted(tuple(p["horarios"]) for p in r.json()) == [("08:00", "20:00"), ("16:00",)]
        # Cada programação gerou os cuidados previstos, como a avulsa.
        ocorrencias = (await db.scalars(select(m.OcorrenciaCuidado).where(
            m.OcorrenciaCuidado.programacao_id.in_([p["id"] for p in r.json()])))).all()
        assert ocorrencias

        # Sem programacoes:criar, o lote é negado.
        so_le = await _create_ilpi_user(db, ilpi, permissions={"programacoes:ler", "planos_cuidados:ler"}, profile_key="leitura")
        await db.commit()
        assert (await client.post(LOTE, headers=_headers(so_le, ilpi_id=ilpi.id), json={"itens": ok})).status_code == 403
    asyncio.run(_with_client(rotina_db, op))


def test_060_concede_a_equipe_multidisciplinar_e_ao_gestor_vetado(migration_db):
    from sqlalchemy import text
    from .test_d3_admissao_migration import _connection, _migrate
    _migrate(migration_db, "060_pais_propostas")
    perfis = set()

    async def ler(conn):
        rows = await conn.execute(text(
            "SELECT DISTINCT pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "JOIN permissoes p ON p.id = pp.permissao_id WHERE p.chave = 'planos_cuidados:propor'"))
        perfis.update(r[0] for r in rows)
    asyncio.run(_connection(migration_db, ler))
    assert perfis == {"fisioterapeuta", "nutricionista", "psicologo", "assistente_social", "ilpi_admin"}
    assert vedada_ao_perfil("ilpi_admin", "planos_cuidados:propor")
