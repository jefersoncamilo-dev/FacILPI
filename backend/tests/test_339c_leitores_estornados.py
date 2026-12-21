"""#342 (fechamento da Sprint 0): leitores ignoram registro estornado.

O #339 filtrou `estornado_em IS NULL` em relatorios, Meu Plantao, plantao
(rotina) e na evidencia nova do PAIS (D5), sem teste proprio. Cada caso aqui
estorna pela API (contrato real) e prova que so o vigente aparece.
"""

import asyncio
from datetime import timedelta

from .test_alertas_gestor import _agora
from .test_alertas_operacionais import _institucional
from .test_d1_pais import _plano_payload
from .test_d2_rotina import _create_ilpi_user, _headers
from .test_d3_admissao import _client
from .test_operacao_escala import _ok
from .test_passagem_plantao import _cenario, passagem_db  # noqa: F401 (fixture: banco no head dos modelos)


def _run(ref, operation):
    asyncio.run(_client(ref, operation))


async def _intercorrencia(client, h, residente_id, tipo, gravidade="leve", horas=1):
    return await _ok(await client.post("/api/intercorrencias/", headers=h, json={
        "residente_id": residente_id, "tipo": tipo, "categoria": "outra", "gravidade": gravidade,
        "ocorrido_em": (_agora() - timedelta(hours=horas)).isoformat()}), 201)


async def _estornar(client, h, rota, registro_id, **extra):
    return await _ok(await client.post(f"/api/{rota}/{registro_id}/estornar", headers=h,
                                       json={"motivo": "Lancado errado", **extra}))


def test_meu_plantao_e_plantao_ignoram_intercorrencia_estornada(passagem_db):
    async def op(client, db):
        ilpi, _, ala_b, x = await _cenario(client, db)
        _, h_ana, _ = await _institucional(db, ilpi, "cuidador")
        _, h_enf, _ = await _institucional(db, ilpi, "enfermagem")
        await _ok(await client.post("/api/plantoes/iniciar", headers=h_ana, json={"area_ids": [ala_b["id"]]}), 201)
        # Leves e recentes: nao viram alerta, entram como motivo/item proprio.
        vigente = await _intercorrencia(client, h_enf, x["rita"].id, "Tosse vigente")
        errada = await _intercorrencia(client, h_enf, x["rita"].id, "Tosse errada")
        await _estornar(client, h_enf, "intercorrencias", errada["id"])

        visao = await _ok(await client.get("/api/meu-plantao/", headers=h_ana))
        rita = next(r for r in visao["residentes"] if r["id"] == x["rita"].id)
        assert "Intercorrência aberta: Tosse vigente" in rita["motivos"]
        assert not [motivo for motivo in rita["motivos"] if "Tosse errada" in motivo]

        itens = await _ok(await client.get("/api/plantao/", headers=h_ana))
        ids = {i["registro_id"] for i in itens if i["origem"] == "intercorrencia"}
        assert vigente["id"] in ids and errada["id"] not in ids
    _run(passagem_db, op)


def test_relatorio_nao_conta_intercorrencia_estornada(passagem_db):
    async def op(client, db):
        ilpi, _, _, x = await _cenario(client, db)  # grave, leve e fora: abertas, agora
        _, h_enf, _ = await _institucional(db, ilpi, "enfermagem")
        hoje = _agora().date()
        periodo = {"de": (hoje - timedelta(days=1)).isoformat(), "ate": (hoje + timedelta(days=1)).isoformat()}

        def por_gravidade(corpo):
            return {c["chave"]: c["total"] for c in corpo["intercorrencias_por_gravidade"]}

        antes = por_gravidade(await _ok(await client.get("/api/relatorios/resumo", headers=h_enf, params=periodo)))
        assert antes == {"grave": 2, "leve": 1}
        await _estornar(client, h_enf, "intercorrencias", x["leve"].id)
        await _estornar(client, h_enf, "intercorrencias", x["grave"].id)
        depois = por_gravidade(await _ok(await client.get("/api/relatorios/resumo", headers=h_enf, params=periodo)))
        assert depois == {"grave": 1}
    _run(passagem_db, op)


def test_pais_recusa_evidencia_nova_estornada(passagem_db):
    # D5: estornado nao vira evidencia nova do PAIS (vinculos antigos ficam).
    async def op(client, db):
        ilpi, _, _, x = await _cenario(client, db)
        coord = await _create_ilpi_user(db, ilpi, profile_key="pais_339c", nome="Coordenadora 339c", permissions={
            "residentes:ler", "planos_cuidados:ler", "planos_cuidados:criar", "planos_cuidados:atualizar",
            "avaliacoes:ler", "avaliacoes:criar", "avaliacoes:corrigir",
            "intercorrencias:ler", "intercorrencias:criar", "intercorrencias:corrigir"})
        await db.commit()
        h = _headers(coord, ilpi_id=ilpi.id)
        residente = x["joao"].id
        plano = await _ok(await client.post("/api/planos-cuidados/", headers=h, json=_plano_payload(residente)), 201)
        await _ok(await client.patch(f"/api/planos-cuidados/{plano['id']}", headers=h, json={"situacao": "em_elaboracao"}))

        av_ok = await _ok(await client.post("/api/avaliacoes/", headers=h, json={"residente_id": residente, "tipo": "Katz"}), 201)
        av_errada = await _ok(await client.post("/api/avaliacoes/", headers=h, json={"residente_id": residente, "tipo": "Morse"}), 201)
        await _estornar(client, h, "avaliacoes", av_errada["id"])
        int_ok = await _intercorrencia(client, h, residente, "Queda vigente")
        int_errada = await _intercorrencia(client, h, residente, "Queda errada")
        await _estornar(client, h, "intercorrencias", int_errada["id"])

        url = f"/api/planos-cuidados/{plano['id']}/necessidades"
        for origem, ref, esperado in (("avaliacao", av_errada["id"], 422), ("intercorrencia", int_errada["id"], 422),
                                      ("avaliacao", av_ok["id"], 201), ("intercorrencia", int_ok["id"], 201)):
            r = await client.post(url, headers=h, json={"descricao": f"N {origem}", "origem": origem, "referencia_id": ref})
            assert r.status_code == esperado, (origem, r.text)
    _run(passagem_db, op)
