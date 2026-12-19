"""Sprint 6 (S6.1, #464): tipo de cuidado na intervenção e detalhes da execução.

O tipo vem da intervenção (lido pelo servidor pela ocorrência); os detalhes são
opcionais, de lista fixa, só com "executada", e valem também no substituto do
estorno. Nada de faixa clínica: são descrições do que foi visto."""
import asyncio
import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from src.application import cuidado_detalhes as cd
from src.application import schemas as s
from src.infrastructure import models as m

from .fuso_teste import fuso_de_manha
from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d2_rotina import (
    D2_ALL, PAIS6, _create_funcionario, _create_ilpi_user, _create_residente, _headers, _headers_aprovador,
    _new_institution, _prog_payload, _with_client, rotina_db,  # noqa: F401
)

FRALDA = {"diurese": True, "volume_urina": "moderado", "aspecto_urina": "clara", "evacuacao": False}


def _agora():
    return datetime.now(timezone.utc).isoformat()


# ---- validação pura ----

def test_validar_por_tipo_normaliza_e_guarda_o_tipo():
    assert cd.validar("troca_fralda", FRALDA) == {"tipo": "troca_fralda", **FRALDA}
    assert cd.validar("mudanca_decubito", {"posicao": "lateral_esquerdo"}) == {
        "tipo": "mudanca_decubito", "posicao": "lateral_esquerdo"}
    assert cd.validar("banho", {"modalidade": "leito"}) == {"tipo": "banho", "modalidade": "leito"}
    # Tudo opcional: nada informado vira None, sem gravar JSON vazio.
    assert cd.validar("troca_fralda", {}) is None
    assert cd.validar("troca_fralda", {"diurese": None}) is None
    assert cd.validar(None, None) is None


@pytest.mark.parametrize("tipo, detalhes, trecho", [
    ("mudanca_decubito", {"diurese": True}, "não pertence"),
    ("troca_fralda", {"aspecto_urina": "escura"}, "lista"),
    ("troca_fralda", {"diurese": "sim"}, "lista"),
    ("troca_fralda", {"tipo": "banho"}, "não pertence"),
    ("troca_fralda", {"diurese": False, "aspecto_urina": "clara"}, "Sem diurese"),
    ("troca_fralda", {"evacuacao": False, "aspecto_fezes": "liquidas"}, "Sem evacuação"),
    ("banho", {"volume_ml": 200}, "não pertence"),
    ("alimentacao", {"percentual": 50}, "não tem campos"),
    ("controle_hidrico", {"volume_ml": 200}, "não tem campos"),
    (None, {"posicao": "dorsal"}, "não tem campos"),
])
def test_validar_recusa(tipo, detalhes, trecho):
    with pytest.raises(cd.DetalhesInvalidos) as erro:
        cd.validar(tipo, detalhes)
    assert trecho in str(erro.value)


def test_resumo_descreve_sem_classificar():
    assert cd.resumo({"tipo": "troca_fralda", **FRALDA}) == ["com diurese", "urina moderada", "urina clara", "sem evacuação"]
    assert cd.resumo({"tipo": "mudanca_decubito", "posicao": "sentado"}) == ["sentado ou semi-sentado"]
    assert cd.resumo(None) == []


def test_schema_tipo_da_lista_e_detalhes_so_com_realizado():
    assert s.IntervencaoCreate(descricao="Troca", tipo_cuidado="Troca fralda").tipo_cuidado == "troca_fralda"
    assert s.IntervencaoPatch(tipo_cuidado=None).tipo_cuidado is None
    with pytest.raises(ValidationError):
        s.IntervencaoCreate(descricao="X", tipo_cuidado="curativo")
    with pytest.raises(ValidationError):
        s.ExecucaoCreate(ocorrencia_id="x", resultado="recusada", ocorrido_em=_agora(), justificativa="Recusou",
                         detalhes={"diurese": True})
    # O cliente não informa o tipo: campo desconhecido no payload.
    with pytest.raises(ValidationError):
        s.ExecucaoCreate(ocorrencia_id="x", resultado="executada", ocorrido_em=_agora(), tipo_cuidado="banho")


# ---- API ----

async def _cenario(client, db, tipos):
    """PAIS vigente com uma intervenção por tipo, cada uma programada; devolve ocorrência de hoje por tipo."""
    ilpi = _new_institution("ILPI S6.1")
    ilpi.fuso_horario = fuso_de_manha()  # 08:00 de hoje ainda está à frente; registrar agora é do mesmo dia.
    user = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | D2_ALL | {"residentes:ler"})
    rev = await _create_funcionario(db, ilpi)
    res = await _create_residente(db, ilpi.id)
    await db.commit()
    h = _headers(user, ilpi_id=ilpi.id)
    h_rt = await _headers_aprovador(db, ilpi.id, user)
    r = await client.post("/api/planos-cuidados/", json={"residente_id": res.id, "data_inicial": "2026-01-01"}, headers=h)
    pid = r.json()["id"]
    assert (await client.patch(f"/api/planos-cuidados/{pid}", json={"situacao": "em_elaboracao"}, headers=h)).status_code == 200
    assert (await client.post(f"/api/planos-cuidados/{pid}/necessidades", json={"descricao": "N"}, headers=h)).status_code == 201
    assert (await client.post(f"/api/planos-cuidados/{pid}/metas", json={"descricao": "M"}, headers=h)).status_code == 201
    intervencoes = {}
    for tipo in tipos:
        r = await client.post(f"/api/planos-cuidados/{pid}/intervencoes", headers=h,
                              json={"descricao": f"Cuidado {tipo}", "tipo_cuidado": tipo})
        assert r.status_code == 201, r.text
        assert r.json()["tipo_cuidado"] == tipo
        intervencoes[tipo] = r.json()["id"]
    assert (await client.post(f"/api/planos-cuidados/{pid}/revisar", json={"funcionario_id": rev.id}, headers=h)).status_code == 200
    assert (await client.post(f"/api/planos-cuidados/{pid}/aprovar", headers=h_rt)).status_code == 200
    assert (await client.post(f"/api/planos-cuidados/{pid}/ativar", headers=h)).status_code == 200
    ocorrencias = {}
    for tipo, iid in intervencoes.items():
        r = await client.post("/api/programacoes-cuidado/", json=_prog_payload(pid, iid), headers=h)
        assert r.status_code == 201, r.text
        ocorr = (await client.get("/api/ocorrencias-cuidado/", params={"programacao_id": r.json()["id"]}, headers=h)).json()
        ocorrencias[tipo] = ocorr[0]["id"]
    return {"ilpi": ilpi, "user": user, "h": h, "res": res, "pid": pid, "oc": ocorrencias}


def _exec(oid, **extra):
    return {"ocorrencia_id": oid, "resultado": "executada", "ocorrido_em": _agora(), **extra}


def test_registro_com_detalhes_plantao_listagem_e_linha_do_tempo(rotina_db):
    async def op(client, db):
        c = await _cenario(client, db, [None, "troca_fralda", "mudanca_decubito", "alimentacao"])
        h, oc = c["h"], c["oc"]

        plantao = {i["registro_id"]: i for i in (await client.get("/api/plantao/", headers=h)).json() if i["origem"] == "cuidado"}
        assert plantao[oc["troca_fralda"]]["tipo_cuidado"] == "troca_fralda"
        assert plantao[oc[None]]["tipo_cuidado"] is None

        r = await client.post("/api/execucoes-cuidado/", json=_exec(oc["troca_fralda"], detalhes=FRALDA), headers=h)
        assert r.status_code == 201, r.text
        assert r.json()["detalhes"] == {"tipo": "troca_fralda", **FRALDA}
        assert r.json()["executor_id"] == c["user"].id
        eid = r.json()["id"]

        # Um toque continua valendo: sem detalhes.
        r = await client.post("/api/execucoes-cuidado/", json=_exec(oc["mudanca_decubito"]), headers=h)
        assert r.status_code == 201 and r.json()["detalhes"] is None

        lista = (await client.get("/api/execucoes-cuidado/", params={"ocorrencia_id": oc["troca_fralda"]}, headers=h)).json()
        assert [(e["tipo_cuidado"], e["detalhes"]["diurese"]) for e in lista] == [("troca_fralda", True)]

        auditoria = (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.registro_id == eid, m.Auditoria.acao == "execucoes_cuidado.registrar"))).one()
        assert json.loads(auditoria.valores_posteriores)["detalhes"]["aspecto_urina"] == "clara"

        r = await client.get(f"/api/residentes/{c['res'].id}/prontuario", params={"origem": "execucao_cuidado"}, headers=h)
        assert r.status_code == 200, r.text
        resumos = [e["resumo"] for e in r.json()["items"]]
        assert any("com diurese, urina moderada, urina clara, sem evacuação" in t for t in resumos), resumos
    asyncio.run(_with_client(rotina_db, op))


def test_detalhes_recusados_pelo_tipo_da_intervencao(rotina_db):
    async def op(client, db):
        c = await _cenario(client, db, [None, "mudanca_decubito", "alimentacao"])
        h, oc = c["h"], c["oc"]
        casos = [
            (oc["mudanca_decubito"], {"diurese": True}),        # campo de outro tipo
            (oc["mudanca_decubito"], {"posicao": "de pe"}),     # fora da lista
            (oc["alimentacao"], {"percentual": 50}),            # tipo sem campos rápidos
            (oc[None], {"posicao": "dorsal"}),                  # intervenção sem tipo
        ]
        for oid, detalhes in casos:
            r = await client.post("/api/execucoes-cuidado/", json=_exec(oid, detalhes=detalhes), headers=h)
            assert r.status_code == 422, (detalhes, r.text)
        r = await client.post("/api/execucoes-cuidado/", json=_exec(oc["mudanca_decubito"], tipo_cuidado="troca_fralda",
                                                                      detalhes={"diurese": True}), headers=h)
        assert r.status_code == 422, r.text
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": oc["mudanca_decubito"], "resultado": "recusada", "ocorrido_em": _agora(),
            "justificativa": "Recusou", "detalhes": {"posicao": "dorsal"}})
        assert r.status_code == 422, r.text
        # Nada foi gravado: a ocorrência segue pendente.
        assert (await client.get(f"/api/ocorrencias-cuidado/{oc['mudanca_decubito']}", headers=h)).json()["pendente"] is True
    asyncio.run(_with_client(rotina_db, op))


def test_substituto_do_estorno_valida_os_detalhes(rotina_db):
    async def op(client, db):
        c = await _cenario(client, db, ["mudanca_decubito"])
        h, oid = c["h"], c["oc"]["mudanca_decubito"]
        r = await client.post("/api/execucoes-cuidado/", json=_exec(oid, detalhes={"posicao": "dorsal"}), headers=h)
        eid = r.json()["id"]
        r = await client.post(f"/api/execucoes-cuidado/{eid}/estornar", headers=h, json={
            "motivo": "Posição errada", "substituto": _exec(oid, detalhes={"diurese": True})})
        assert r.status_code == 422, r.text
        original = (await client.get(f"/api/execucoes-cuidado/{eid}", headers=h)).json()
        assert original["estornado_em"] is None  # nada mudou com o substituto inválido
        r = await client.post(f"/api/execucoes-cuidado/{eid}/estornar", headers=h, json={
            "motivo": "Posição errada", "substituto": _exec(oid, detalhes={"posicao": "lateral_direito"})})
        assert r.status_code == 200, r.text
        assert r.json()["substituto"]["detalhes"] == {"tipo": "mudanca_decubito", "posicao": "lateral_direito"}
        # O original fica como estava (append-only).
        original = (await client.get(f"/api/execucoes-cuidado/{eid}", headers=h)).json()
        assert original["detalhes"] == {"tipo": "mudanca_decubito", "posicao": "dorsal"} and original["estornado_em"]
    asyncio.run(_with_client(rotina_db, op))


def test_nova_versao_copia_o_tipo_e_cross_tenant(rotina_db):
    async def op(client, db):
        c = await _cenario(client, db, ["banho"])
        h = c["h"]
        r = await client.post(f"/api/planos-cuidados/{c['pid']}/nova-versao", json={"motivo": "Revisão"}, headers=h)
        assert r.status_code == 201, r.text
        copia = (await db.execute(m.PaisIntervencao.__table__.select().where(
            m.PaisIntervencao.plano_id == r.json()["id"]))).mappings().one()
        assert copia["tipo_cuidado"] == "banho"

        outra = _new_institution("Outra ILPI")
        intruso = await _create_ilpi_user(db, outra, permissions=D2_ALL, profile_key="d2-outra")
        await db.commit()
        r = await client.post("/api/execucoes-cuidado/", json=_exec(c["oc"]["banho"], detalhes={"modalidade": "leito"}),
                              headers=_headers(intruso, ilpi_id=outra.id))
        assert r.status_code == 404, r.text
    asyncio.run(_with_client(rotina_db, op))


def test_064_upgrade_downgrade(migration_db):
    from .test_d3_admissao_migration import _migrate
    _migrate(migration_db, "064_tipo_cuidado_detalhes")
    _migrate(migration_db, "063_motivo_sob_demanda", command="downgrade")
    _migrate(migration_db, "064_tipo_cuidado_detalhes")
