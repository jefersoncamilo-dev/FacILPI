"""#383 (pós-QA E2.2, P15): vínculo entre médico e residente.

Médico sem vínculo: sem ficha, sem prontuário e sem prescrição para a residente
(403 + negativa na auditoria); lista de residentes segue aberta (Emergência).
Com vínculo: acesso normal. Encerrar o vínculo corta o acesso de novo. Os demais
perfis não mudam. Cadastro auditado, só médico da ILPI, sem duplicar ativo.
"""
import asyncio
import json
from datetime import date

from sqlalchemy import select

from .test_379_matriz_permissoes import _ilpi_e_equipe, api_db, migration_db  # noqa: F401 (fixture)
from .test_d2_rotina import _headers, _new_id
from .test_d3_admissao import _client
from .test_d3_admissao_migration import _migrate
from src.infrastructure import models as m


async def _residente(db, ilpi, nome="Maria Sintética"):
    res = m.Residente(id=_new_id(), instituicao_id=ilpi.id, nome=nome, data_nascimento=date(1940, 1, 1))
    db.add(res)
    await db.commit()
    return res


async def _func(db, user):
    return (await db.scalars(select(m.Funcionario).where(m.Funcionario.usuario_id == user.id))).one()


def _prescricao(res_id, med_id):
    return {"residente_id": res_id, "medicamento_id": med_id, "dose": "1", "unidade": "cp", "via": "oral",
            "inicio": "2026-12-01"}


def test_medico_sem_vinculo_nao_abre_nem_prescreve_com_vinculo_sim(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        res = await _residente(db, ilpi)
        hm = _headers(equipe["medico"], ilpi_id=ilpi.id)
        hg = _headers(equipe["ilpi_admin"], ilpi_id=ilpi.id)
        he = _headers(equipe["enfermagem"], ilpi_id=ilpi.id)
        med = await client.post("/api/medicamentos/", headers=he, json={"nome": "Metformina"})
        assert med.status_code == 201, med.text
        med_id = med.json()["id"]

        # Sem vínculo: lista aberta (Emergência), ficha, prontuário e prescrição negados.
        assert (await client.get("/api/residentes/", headers=hm)).status_code == 200
        for r in (await client.get(f"/api/residentes/{res.id}", headers=hm),
                  await client.get(f"/api/residentes/{res.id}/prontuario", headers=hm),
                  await client.post("/api/prescricoes/", headers=hm, json=_prescricao(res.id, med_id))):
            assert r.status_code == 403 and r.json()["detail"]["code"] == "SEM_VINCULO_MEDICO", r.text
        negativas = [json.loads(a.valores_posteriores) for a in (await db.scalars(select(m.Auditoria).where(
            m.Auditoria.acao == "acesso.negado", m.Auditoria.usuario_id == equipe["medico"].id))).all()]
        assert len(negativas) == 3 and {n["residente_id"] for n in negativas} == {res.id}
        assert {n["permissao"] for n in negativas} == {"vinculo_medico"}
        # Outros perfis não dependem de vínculo.
        assert (await client.get(f"/api/residentes/{res.id}", headers=he)).status_code == 200

        # Vínculo pelo Gestor: só médico da ILPI, sem duplicar o ativo.
        medicos = (await client.get("/api/vinculos-medicos/medicos", headers=hg)).json()
        func_med = await _func(db, equipe["medico"])
        assert [x["funcionario_id"] for x in medicos] == [func_med.id]
        nao_medico = await _func(db, equipe["enfermagem"])
        r = await client.post("/api/vinculos-medicos/", headers=hg,
                              json={"residente_id": res.id, "funcionario_id": nao_medico.id})
        assert r.status_code == 422, r.text
        r = await client.post("/api/vinculos-medicos/", headers=hg,
                              json={"residente_id": res.id, "funcionario_id": func_med.id})
        assert r.status_code == 201 and r.json()["medico_nome"] == func_med.nome, r.text
        vinculo_id = r.json()["id"]
        r = await client.post("/api/vinculos-medicos/", headers=hg,
                              json={"residente_id": res.id, "funcionario_id": func_med.id})
        assert r.status_code == 409, r.text
        # Cadastrar vínculo não é do médico nem da enfermagem.
        assert (await client.post("/api/vinculos-medicos/", headers=hm,
                                  json={"residente_id": res.id, "funcionario_id": func_med.id})).status_code == 403

        # Com vínculo: acesso normal e prescrição com o médico da sessão.
        assert (await client.get(f"/api/residentes/{res.id}", headers=hm)).status_code == 200
        assert (await client.get(f"/api/residentes/{res.id}/prontuario", headers=hm)).status_code == 200
        r = await client.post("/api/prescricoes/", headers=hm, json=_prescricao(res.id, med_id))
        assert r.status_code == 201 and r.json()["prescritor_nome"] == func_med.nome, r.text
        listados = (await client.get("/api/vinculos-medicos/", headers=he, params={"residente_id": res.id})).json()
        assert [v["medico_nome"] for v in listados] == [func_med.nome]

        # Encerrar corta o acesso de novo; o histórico fica.
        r = await client.post(f"/api/vinculos-medicos/{vinculo_id}/encerrar", headers=hg)
        assert r.status_code == 200 and r.json()["situacao"] == "encerrado", r.text
        assert (await client.get(f"/api/residentes/{res.id}", headers=hm)).status_code == 403
        todos = (await client.get("/api/vinculos-medicos/", headers=hg,
                                  params={"residente_id": res.id, "incluir_encerrados": True})).json()
        assert [v["situacao"] for v in todos] == ["encerrado"]
        acoes = set((await db.scalars(select(m.Auditoria.acao).where(
            m.Auditoria.entidade == "residente_medicos"))).all())
        assert acoes == {"vinculo_medico.criar", "vinculo_medico.encerrar"}
    asyncio.run(_client(api_db, operation))


def test_vinculo_de_outra_ilpi_nao_vale(api_db):
    async def operation(client, db):
        ilpi_a, equipe_a = await _ilpi_e_equipe(db)
        ilpi_b, equipe_b = await _ilpi_e_equipe(db)
        res_b = await _residente(db, ilpi_b, "Residente B")
        hg_a = _headers(equipe_a["ilpi_admin"], ilpi_id=ilpi_a.id)
        func_med_a = await _func(db, equipe_a["medico"])
        r = await client.post("/api/vinculos-medicos/", headers=hg_a,
                              json={"residente_id": res_b.id, "funcionario_id": func_med_a.id})
        assert r.status_code == 404, r.text
        assert (await client.get("/api/vinculos-medicos/", headers=hg_a,
                                 params={"residente_id": res_b.id})).status_code == 404
    asyncio.run(_client(api_db, operation))


def test_052_upgrade_downgrade_sem_vinculo(migration_db):
    _migrate(migration_db, "052_residente_medicos")
    _migrate(migration_db, "051_matriz_permissoes", command="downgrade")
    _migrate(migration_db, "052_residente_medicos")
