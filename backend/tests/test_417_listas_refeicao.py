"""#417 (P18, decisão do PO): frequência e perfil responsável do PAIS em lista
fixa (perfil só da equipe técnica) e refeição como campo fixo da intervenção,
que decide o "Quanto comeu" no lugar do nome. Texto antigo segue legível."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.application import schemas as s
from src.application.tempo import zona
from src.infrastructure import models as m

from .test_379_matriz_permissoes import migration_db  # noqa: F401
from .test_d2_rotina import (
    D2_ALL, PAIS6, _create_funcionario, _create_ilpi_user, _create_residente, _headers, _headers_aprovador,
    _new_institution, _prog_payload, _with_client, rotina_db,  # noqa: F401
)


def test_frequencia_perfil_e_refeicao_so_da_lista():
    i = s.IntervencaoCreate(descricao="Almoço", frequencia="Diária", perfil_responsavel="Enfermagem", refeicao="almoco")
    assert (i.frequencia, i.perfil_responsavel, i.refeicao) == ("diaria", "enfermagem", "ALMOCO")
    assert s.IntervencaoCreate(descricao="Curativo", frequencia="Sob demanda").frequencia == "sob_demanda"
    assert s.IntervencaoCreate(descricao="Lanche", refeicao="LANCHE_TARDE").refeicao == "LANCHE_TARDE"
    assert s.IntervencaoPatch(frequencia=None, perfil_responsavel=None, refeicao=None).refeicao is None
    for campo, valor in (("frequencia", "2x ao dia"), ("perfil_responsavel", "cuidador"), ("refeicao", "merenda")):
        with pytest.raises(ValidationError):
            s.IntervencaoCreate(descricao="X", **{campo: valor})
    # Programar horários: a área responsável também é da equipe técnica.
    with pytest.raises(ValidationError):
        s.ProgramacaoPatch(perfil_responsavel="Cuidadores")
    assert s.ProgramacaoPatch(perfil_responsavel="assistente_social").perfil_responsavel == "assistente_social"


def test_refeicao_chega_ao_plantao_a_correcao_e_a_nova_versao(rotina_db):
    async def op(client, db):
        ilpi = _new_institution()
        user = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | D2_ALL)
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
        r = await client.post(f"/api/planos-cuidados/{pid}/intervencoes", headers=h, json={
            "descricao": "Oferecer a refeição", "frequencia": "diaria", "perfil_responsavel": "nutricionista", "refeicao": "ALMOCO"})
        assert r.status_code == 201, r.text
        assert (r.json()["frequencia"], r.json()["perfil_responsavel"], r.json()["refeicao"]) == ("diaria", "nutricionista", "ALMOCO")
        iid = r.json()["id"]
        r = await client.post(f"/api/planos-cuidados/{pid}/intervencoes", headers=h, json={"descricao": "Banho", "perfil_responsavel": "cuidador"})
        assert r.status_code == 422, r.text
        assert (await client.post(f"/api/planos-cuidados/{pid}/revisar", json={"funcionario_id": rev.id}, headers=h)).status_code == 200
        assert (await client.post(f"/api/planos-cuidados/{pid}/aprovar", headers=h_rt)).status_code == 200
        assert (await client.post(f"/api/planos-cuidados/{pid}/ativar", headers=h)).status_code == 200

        r = await client.post("/api/programacoes-cuidado/", json={**_prog_payload(pid, iid), "perfil_responsavel": "Cuidador"}, headers=h)
        assert r.status_code == 422, r.text
        # O horário é o próximo minuto (fuso da ILPI), sempre no dia de hoje: com 08:00 e
        # 20:00, depois das 21h só sobrava o item de amanhã, e a regra do E1.4 recusa
        # registrar como feito hoje um item de outro dia. Só se materializa o futuro, e
        # no último minuto do dia o próximo minuto já é amanhã: espera a virada.
        fuso = zona(None)
        while True:
            agora_local = datetime.now(timezone.utc).astimezone(fuso)
            alvo = (agora_local + timedelta(minutes=1)).replace(second=0, microsecond=0)
            if alvo.date() == agora_local.date():
                break
            await asyncio.sleep((alvo - agora_local).total_seconds() + 1)
        r = await client.post("/api/programacoes-cuidado/", headers=h, json={
            **_prog_payload(pid, iid), "horarios": [alvo.strftime("%H:%M")], "perfil_responsavel": "nutricionista"})
        assert r.status_code == 201, r.text

        itens = [i for i in (await client.get("/api/plantao/", headers=h)).json() if i["origem"] == "cuidado"]
        assert itens and {i["refeicao"] for i in itens} == {"ALMOCO"}
        de_hoje = [i for i in itens if datetime.fromisoformat(i["previsto_em"].replace("Z", "+00:00")).astimezone(fuso).date()
                   == agora_local.date()]
        assert de_hoje, itens
        r = await client.post("/api/execucoes-cuidado/", headers=h, json={
            "ocorrencia_id": de_hoje[0]["registro_id"], "resultado": "executada",
            "ocorrido_em": datetime.now(timezone.utc).isoformat(), "percentual_consumido": 75,
            "justificativa_divergencia": "Registro de teste"})
        assert r.status_code == 201, r.text
        execs = (await client.get("/api/execucoes-cuidado/", params={"ocorrencia_id": de_hoje[0]["registro_id"]}, headers=h)).json()
        assert [(e["refeicao"], e["percentual_consumido"]) for e in execs] == [("ALMOCO", 75)]

        r = await client.post(f"/api/planos-cuidados/{pid}/nova-versao", json={"motivo": "Revisão"}, headers=h)
        assert r.status_code == 201, r.text
        copia = (await db.execute(m.PaisIntervencao.__table__.select().where(
            m.PaisIntervencao.plano_id == r.json()["id"]))).mappings().one()
        assert (copia["refeicao"], copia["frequencia"], copia["perfil_responsavel"]) == ("ALMOCO", "diaria", "nutricionista")
    asyncio.run(_with_client(rotina_db, op))


def test_059_upgrade_downgrade(migration_db):
    from .test_d3_admissao_migration import _migrate
    _migrate(migration_db, "059_intervencao_refeicao")
    _migrate(migration_db, "058_registro_violencia", command="downgrade")
    _migrate(migration_db, "059_intervencao_refeicao")
