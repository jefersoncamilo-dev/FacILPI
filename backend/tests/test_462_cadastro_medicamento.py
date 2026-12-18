"""#462: cadastro de medicamento no catálogo, fora da prescrição.

A tela Medicação passa a oferecer o cadastro a quem tem ``medicamentos:criar``
(Enfermagem, RT e Gestor), independente de ``prescricoes:criar`` (só do Médico,
E2.1). O backend não muda: estes testes travam o contrato de que a tela depende,
com os 10 perfis padrão provisionados como em produção.

- RBAC: quem cadastra e quem recebe 403 (com ``acesso.negado`` na auditoria).
  O Médico continua sem a chave (decisão M1).
- ``/auth/permissoes`` (o que a tela lê) coerente com a autorização.
- E3.6: nome + concentração repetidos dão 409 ``MEDICAMENTO_DUPLICADO``, só
  dentro da mesma ILPI.
- Cross-tenant: o catálogo de outra ILPI não aparece, e o id dela dá 404.
- ILPI e autor vêm da sessão; payload com esses campos é recusado.

Somente bancos descartáveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio

from sqlalchemy import select

from .test_379_matriz_permissoes import _ilpi_e_equipe, _negativas, api_db  # noqa: F401
from .test_d2_rotina import _headers
from .test_d3_admissao import _client
from src.infrastructure import models as m

MED = "/api/medicamentos/"
CADASTRAM = ("enfermagem", "responsavel_tecnico", "ilpi_admin")
NAO_CADASTRAM = ("medico", "cuidador", "administrativo", "fisioterapeuta", "nutricionista",
                 "psicologo", "assistente_social")


def test_quem_cadastra_medicamento_no_catalogo(api_db):
    async def operation(client, db):
        ilpi, equipe = await _ilpi_e_equipe(db)
        for chave in CADASTRAM:
            user = equipe[chave]
            h = _headers(user, ilpi_id=ilpi.id)
            chaves = set((await client.get("/api/auth/permissoes", headers=h)).json()["permissoes"])
            assert "medicamentos:criar" in chaves, chave
            r = await client.post(MED, headers=h, json={"nome": f"Remédio {chave}", "concentracao": "10 mg",
                                                        "principio_ativo": "teste"})
            assert r.status_code == 201, f"{chave}: {r.text}"
            assert r.json()["ilpi_id"] == ilpi.id and r.json()["autor_id"] == user.id
        for chave in NAO_CADASTRAM:
            user = equipe[chave]
            h = _headers(user, ilpi_id=ilpi.id)
            chaves = set((await client.get("/api/auth/permissoes", headers=h)).json()["permissoes"])
            assert "medicamentos:criar" not in chaves, chave
            r = await client.post(MED, headers=h, json={"nome": f"Remédio {chave}"})
            assert r.status_code == 403, f"{chave}: {r.status_code} {r.text}"
            ultima = (await _negativas(db, user.id))[-1]
            assert ultima["perfil"] == chave and ultima["permissao"] == "medicamentos:criar"
        # O Médico prescreve e lê o catálogo, mas não cadastra (M1).
        h = _headers(equipe["medico"], ilpi_id=ilpi.id)
        chaves = set((await client.get("/api/auth/permissoes", headers=h)).json()["permissoes"])
        assert {"prescricoes:criar", "medicamentos:ler"} <= chaves
        nomes = {x["nome"] for x in (await client.get(MED, headers=h)).json()}
        assert nomes == {f"Remédio {c}" for c in CADASTRAM}
        auditados = (await db.scalars(select(m.Auditoria).where(m.Auditoria.entidade == "medicamentos",
                                                                 m.Auditoria.acao == "medicamentos.criar"))).all()
        assert len(auditados) == len(CADASTRAM)
    asyncio.run(_client(api_db, operation))


def test_catalogo_duplicidade_e_isolamento_entre_ilpis(api_db):
    async def operation(client, db):
        ilpi_a, equipe_a = await _ilpi_e_equipe(db)
        ilpi_b, equipe_b = await _ilpi_e_equipe(db)
        ha = _headers(equipe_a["enfermagem"], ilpi_id=ilpi_a.id)
        hb = _headers(equipe_b["enfermagem"], ilpi_id=ilpi_b.id)

        r = await client.post(MED, headers=ha, json={"nome": "Metformina", "concentracao": "500 mg",
                                                     "principio_ativo": "metformina"})
        assert r.status_code == 201, r.text
        med_a = r.json()["id"]
        # E3.6: o mesmo remédio escrito de outro jeito, na mesma ILPI, é recusado.
        for repetido in ({"nome": "METFORMINA 500 MG"}, {"nome": "metformina", "concentracao": "500mg"}):
            r = await client.post(MED, headers=_headers(equipe_a["responsavel_tecnico"], ilpi_id=ilpi_a.id),
                                  json=repetido)
            assert r.status_code == 409 and r.json()["detail"]["code"] == "MEDICAMENTO_DUPLICADO", r.text
            assert r.json()["detail"]["message"] == "'Metformina 500 mg' já está no catálogo. Use o cadastro existente."

        # Outra ILPI: o nome é livre, e um catálogo não enxerga o outro.
        r = await client.post(MED, headers=hb, json={"nome": "Metformina", "concentracao": "500 mg"})
        assert r.status_code == 201, r.text
        med_b = r.json()["id"]
        assert [x["id"] for x in (await client.get(MED, headers=hb)).json()] == [med_b]
        assert [x["id"] for x in (await client.get(MED, headers=ha)).json()] == [med_a]
        assert (await client.get(f"{MED}{med_a}", headers=hb)).status_code == 404
        r = await client.patch(f"{MED}{med_a}", headers=_headers(equipe_b["ilpi_admin"], ilpi_id=ilpi_b.id),
                               json={"nome": "Trocado"})
        assert r.status_code == 404, r.text
        assert (await db.get(m.Medicamento, med_a)).nome == "Metformina"

        # ILPI e autor vêm da sessão: o payload não escolhe.
        for campo, valor in (("ilpi_id", ilpi_b.id), ("autor_id", equipe_b["enfermagem"].id)):
            r = await client.post(MED, headers=ha, json={"nome": "Losartana", campo: valor})
            assert r.status_code == 422, r.text
        assert len((await db.scalars(select(m.Medicamento).where(m.Medicamento.ilpi_id == ilpi_a.id))).all()) == 1
    asyncio.run(_client(api_db, operation))
