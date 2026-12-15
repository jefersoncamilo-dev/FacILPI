"""#373 (pós-QA E1.6): faixas de sinais vitais por ILPI.

- Faixa possível: fora dela o POST (e o substituto do estorno) recusa com 422 claro.
- Faixa de alerta: valor aceito, marcado em ``fora_da_faixa``, vira alerta
  ``sinal_vital_alterado`` na Central e entra na Passagem; estorno tira o alerta.
- Sem faixas configuradas (P6 sem valor): nada muda.
- Configuração pela tela de Configurações, com validação de coerência.

Somente bancos descartáveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
from datetime import timedelta

from sqlalchemy import select

from src.application import alertas, passagem
from src.infrastructure import models as m

from .test_339_estorno_avaliacao_sinal_vital import CLINICO, _ilpi, api_db  # noqa: F401 (fixture)
from .test_alertas_gestor import _agora, _alertas, _por_regra
from .test_alertas_operacionais import _institucional
from .test_d2_rotina import _create_ilpi_user, _headers
from .test_d3_admissao import _client
from .test_operacao_escala import _ok
from .test_passagem_plantao import _cenario

LIMITES = {
    "temperatura": {"minimo_possivel": 30, "maximo_possivel": 45, "alerta_abaixo_de": 35, "alerta_acima_de": 37.8},
    "saturacao": {"minimo_possivel": 50, "alerta_abaixo_de": 92},
    "pa_invertida": "bloquear",
}


async def _limites(db, ilpi_id, limites=LIMITES):
    params = await db.get(m.ParametrosIlpi, ilpi_id)
    if params is None:
        params = m.ParametrosIlpi(ilpi_id=ilpi_id)
        db.add(params)
    params.limites_sinais_vitais = limites
    await db.commit()


def test_sem_faixas_nada_muda(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, permissions=CLINICO | {"alertas:ler"})
        r = await client.post("/api/sinais-vitais/", headers=h, json={
            "residente_id": res.id, "temperatura": 50, "saturacao": 40, "pressao_sistolica": 80, "pressao_diastolica": 90})
        assert r.status_code == 201, r.text
        assert r.json()["fora_da_faixa"] == []
        assert not _por_regra(await _alertas(client, h), "sinal_vital_alterado")
    asyncio.run(_client(api_db, op))


def test_valor_impossivel_recusado_com_mensagem_clara(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        await _limites(db, ilpi.id)
        r = await client.post("/api/sinais-vitais/", headers=h, json={"residente_id": res.id, "temperatura": 360})
        assert r.status_code == 422
        detalhe = r.json()["detail"]
        assert detalhe["code"] == "SINAL_VITAL_IMPOSSIVEL"
        assert "Temperatura 360 °C não é um valor possível (aceito entre 30 e 45 °C)." in detalhe["message"]
        r = await client.post("/api/sinais-vitais/", headers=h, json={
            "residente_id": res.id, "pressao_sistolica": 80, "pressao_diastolica": 120})
        assert r.status_code == 422 and "sistólica precisa ser maior" in r.json()["detail"]["message"]
        assert (await db.scalars(select(m.SinalVital.id).where(m.SinalVital.residente_id == res.id))).first() is None

        # O substituto do estorno passa pela mesma faixa: recusado, o estorno não acontece.
        original = await _ok(await client.post("/api/sinais-vitais/", headers=h, json={
            "residente_id": res.id, "temperatura": 36.5}), 201)
        r = await client.post(f"/api/sinais-vitais/{original['id']}/estornar", headers=h, json={
            "motivo": "Digitado errado", "substituto": {"temperatura": 3.65}})
        assert r.status_code == 422
        assert (await client.get(f"/api/sinais-vitais/{original['id']}", headers=h)).json()["estornado_em"] is None
    asyncio.run(_client(api_db, op))


def test_valor_alterado_aceito_destacado_alerta_e_estorno_resolve(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db, permissions=CLINICO | {"alertas:ler"})
        await _limites(db, ilpi.id)
        alterada = await _ok(await client.post("/api/sinais-vitais/", headers=h, json={
            "residente_id": res.id, "temperatura": 38.5, "saturacao": 90}), 201)
        assert [i["campo"] for i in alterada["fora_da_faixa"]] == ["temperatura", "saturacao"]
        assert alterada["fora_da_faixa"][0]["texto"] == "Temperatura 38,5 °C (acima de 37,8)"

        lista = (await client.get("/api/sinais-vitais/", headers=h, params={"residente_id": res.id})).json()
        assert lista[0]["fora_da_faixa"] == alterada["fora_da_faixa"]

        itens = _por_regra(await _alertas(client, h), "sinal_vital_alterado")
        assert len(itens) == 1
        a = itens[0]
        assert (a["natureza"], a["gravidade"], a["categoria"]) == ("alerta", "critico", "plantao")
        assert a["residente_id"] == res.id and a["referencia_id"] == alterada["id"]
        assert "Temperatura 38,5 °C" in a["detalhe"] and "Saturação 90 %" in a["detalhe"]

        # Estorno com substituto na faixa: o alerta some (resolução pela fonte).
        r = await client.post(f"/api/sinais-vitais/{alterada['id']}/estornar", headers=h, json={
            "motivo": "Termômetro errado", "substituto": {"temperatura": 36.8, "saturacao": 96}})
        assert r.status_code == 200, r.text
        assert r.json()["substituto"]["fora_da_faixa"] == []
        assert not _por_regra(await _alertas(client, h), "sinal_vital_alterado")

        # Só vale a última aferição vigente: nova alterada volta a alertar; uma normal depois resolve.
        await _ok(await client.post("/api/sinais-vitais/", headers=h, json={"residente_id": res.id, "saturacao": 88}), 201)
        assert len(_por_regra(await _alertas(client, h), "sinal_vital_alterado")) == 1
        await _ok(await client.post("/api/sinais-vitais/", headers=h, json={"residente_id": res.id, "saturacao": 97}), 201)
        assert not _por_regra(await _alertas(client, h), "sinal_vital_alterado")

        # Aferição alterada com mais de 24 h não alerta.
        db.add(m.SinalVital(residente_id=res.id, ilpi_id=ilpi.id, saturacao=80, data=_agora() - timedelta(hours=30)))
        await db.commit()
        assert not _por_regra(await _alertas(client, h), "sinal_vital_alterado")
    asyncio.run(_client(api_db, op))


def test_alerta_respeita_rbac_e_entra_na_passagem(api_db):
    assert "sinal_vital_alterado" not in passagem.REGRAS_COBERTAS_POR_ATIVIDADE | passagem.REGRAS_FORA_DA_PASSAGEM
    assert alertas.ORIGEM_DA_REGRA["sinal_vital_alterado"] == {"sinais_vitais:ler"}

    async def op(client, db):
        ilpi, hg, ala_b, x = await _cenario(client, db)
        await _limites(db, ilpi.id)
        sv = m.SinalVital(residente_id=x["hilda"].id, ilpi_id=ilpi.id, temperatura=39.2, data=_agora() - timedelta(minutes=5))
        fora = m.SinalVital(residente_id=x["joao"].id, ilpi_id=ilpi.id, temperatura=39.0, data=_agora() - timedelta(minutes=5))
        db.add_all([sv, fora])
        await db.commit()

        # Sem sinais_vitais:ler a Central não mostra o alerta.
        sem = await _create_ilpi_user(db, ilpi, profile_key="sem_sv", nome="Sem sinais",
                                      permissions={"alertas:ler", "residentes:ler"})
        await db.commit()
        assert not _por_regra(await _alertas(client, _headers(sem, ilpi_id=ilpi.id)), "sinal_vital_alterado")

        _, h_ju, _ = await _institucional(db, ilpi, "enfermagem")
        await _ok(await client.post("/api/plantoes/iniciar", headers=h_ju, json={"area_ids": [ala_b["id"]]}), 201)
        previa = await _ok(await client.get("/api/passagens/previa", headers=h_ju))
        itens = [i for i in previa["itens"] if i.get("regra") == "sinal_vital_alterado"]
        assert [i["referencia_id"] for i in itens] == [sv.id], "só Hilda (Ala B); João está fora da área"
    asyncio.run(_client(api_db, op))


def test_configuracao_das_faixas(api_db):
    async def op(client, db):
        ilpi, user, res, h = await _ilpi(db)
        gestor = await _create_ilpi_user(db, ilpi, profile_key="cfg", nome="Gestor faixas",
                                         permissions={"configuracoes:ler", "configuracoes:atualizar"})
        await db.commit()
        hc = _headers(gestor, ilpi_id=ilpi.id)
        r = await client.get("/api/configuracoes/", headers=hc)
        assert r.status_code == 200 and r.json()["limites_sinais_vitais"] is None
        r = await client.put("/api/configuracoes/", headers=hc, json={"limites_sinais_vitais": LIMITES})
        assert r.status_code == 200, r.text
        salvo = r.json()["limites_sinais_vitais"]
        assert salvo["temperatura"]["alerta_acima_de"] == 37.8 and salvo["pa_invertida"] == "bloquear"
        assert "maximo_possivel" not in salvo["saturacao"], "campo vazio não é gravado"
        # Incoerente ou sinal sem faixa (peso): 422.
        ruim = {"temperatura": {"alerta_abaixo_de": 38, "alerta_acima_de": 37}}
        assert (await client.put("/api/configuracoes/", headers=hc, json={"limites_sinais_vitais": ruim})).status_code == 422
        assert (await client.put("/api/configuracoes/", headers=hc, json={"limites_sinais_vitais": {"peso": {}}})).status_code == 422
        # Sem permissão de atualizar: 403. Apagar volta a "sem faixas".
        assert (await client.put("/api/configuracoes/", headers=h, json={"limites_sinais_vitais": None})).status_code == 403
        r = await client.put("/api/configuracoes/", headers=hc, json={"limites_sinais_vitais": None})
        assert r.status_code == 200 and r.json()["limites_sinais_vitais"] is None
    asyncio.run(_client(api_db, op))
