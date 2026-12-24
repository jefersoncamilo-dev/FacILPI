"""Revalidação R16 e R17: residente parado em Documentação abre a ficha e a admissão.

Sem leito, sem PAIS, sem Katz e sem documentos, cada quadro do prontuário
responde 200 com o vazio certo, e o detalhe da admissão diz o que falta.
"""
from datetime import timedelta

import pytest

from src.infrastructure import models as m

from .test_alertas_gestor import _agora, _run, alertas_db  # noqa: F401
from .test_alertas_operacionais import _institucional
from .test_d2_rotina import _new_institution


async def _em_documentacao(client, db):
    ilpi = _new_institution()
    ilpi.fuso_horario = "America/Sao_Paulo"
    _, h, _ = await _institucional(db, ilpi, "ilpi_admin")
    db.add(m.ParametrosIlpi(ilpi_id=ilpi.id, documentos_obrigatorios_admissao=["RG"],
                            escalas_obrigatorias_admissao=["katz"], grau_obrigatorio_admissao=True))
    await db.commit()
    r = await client.post("/api/residentes/", headers=h, json={
        "nome": "Residente em Admissão (QA)", "data_nascimento": "1940-01-01", "sexo": "M"})
    assert r.status_code == 201, r.text
    residente = r.json()["id"]
    r = await client.post("/api/admissoes/", headers=h, json={"residente_id": residente})
    assert r.status_code == 201, r.text
    admissao = r.json()
    for etapa in ("triagem", "documentacao"):
        r = await client.post(f"/api/admissoes/{admissao['id']}/avancar", headers=h,
                              json={"lock_version": admissao["lock_version"], "etapa_destino": etapa})
        assert r.status_code == 200, r.text
        admissao = r.json()
    return ilpi, h, residente, admissao


@pytest.mark.parametrize("perfil", ["ilpi_admin", "responsavel_tecnico", "enfermagem"])
def test_r16_quadros_de_hoje_e_resumo_abrem_vazios(alertas_db, perfil):  # noqa: F811
    async def op(client, db):
        ilpi, h, residente, _ = await _em_documentacao(client, db)
        if perfil != "ilpi_admin":
            _, h, _ = await _institucional(db, ilpi, perfil)
        filtro = {"residente_id": residente}
        for url, params in (
            ("/api/plantao/", {**filtro, "a_partir_de": (_agora() - timedelta(hours=24)).isoformat()}),
            ("/api/sinais-vitais/", {**filtro, "vigentes": True}),
            ("/api/intercorrencias/", filtro),
            ("/api/planos-cuidados/", filtro),
            ("/api/prescricoes/", filtro),
            ("/api/doses-previstas/", filtro),
            ("/api/administracoes/", filtro),
            ("/api/graus-dependencia/", filtro),
        ):
            r = await client.get(url, headers=h, params=params)
            assert r.status_code == 200 and r.json() == [], (url, r.status_code, r.text)
        for url in ("/api/central-alertas/", f"/api/residentes/{residente}", f"/api/residentes/{residente}/prontuario"):
            r = await client.get(url, headers=h)
            assert r.status_code == 200, (url, r.text)
    _run(alertas_db, op)


def test_r17_detalhe_da_admissao_em_documentacao_abre_e_diz_o_que_falta(alertas_db):  # noqa: F811
    async def op(client, db):
        _, h, residente, admissao = await _em_documentacao(client, db)
        base = f"/api/admissoes/{admissao['id']}"
        r = await client.get(base, headers=h)
        assert r.status_code == 200, r.text
        assert (r.json()["situacao"], r.json()["residente_id"]) == ("documentacao", residente)
        r = await client.get(base + "/pendencias", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["requisitos_cumpridos"] is False
        assert {p["codigo"] for p in r.json()["pendencias"]} >= {
            "documentacao_pendente", "avaliacao_requerida_pendente", "grau_pendente",
            "contrato_pendente", "quarto_leito_pendente", "pais_pendente"}
        r = await client.get(base + "/historico", headers=h)
        assert r.status_code == 200, r.text
        assert [x["etapa_destino"] for x in r.json()][-1:] and {x["etapa_destino"] for x in r.json()} >= {"triagem", "documentacao"}
    _run(alertas_db, op)
