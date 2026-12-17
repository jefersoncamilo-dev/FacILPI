"""Pós-QA E5.6 (D59): a passagem traz sozinha o que a Coordenação precisa saber.

- Sinal vital na faixa de alerta (E1.6) chega com o valor no título.
- Dose recusada ou não administrada no plantão entra como item, com o
  medicamento, a dose e o motivo; só a área de quem entrega, só para quem lê
  medicação. É fato registrado: a situação atual só muda com o estorno.
- Intercorrência aberta já entrava (sem mudança).
P29: a passagem segue indo para o próximo turno, como hoje.

Somente bancos descartáveis (SQLite em tmp_path; PostgreSQL via D3_TEST_POSTGRES_URL).
"""

import asyncio
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.infrastructure import models as m

from .test_373_sinais_vitais_limites import _limites
from .test_alertas_gestor import _agora
from .test_alertas_operacionais import _institucional
from .test_d2_rotina import _create_ilpi_user, _headers
from .test_d3_admissao import _client
from .test_operacao_escala import _ok
from .test_passagem_plantao import URL, _cenario, passagem_db  # noqa: F401 (fixture)

MEDICACAO = {"residentes:ler", "medicamentos:ler", "medicamentos:criar", "prescricoes:ler", "prescricoes:criar",
             "prescricoes:atualizar"}


async def _recusar(client, db, h_med, h_reg, residente_id, med_id, resultado="recusada", motivo="Recusou, disse estar enjoada"):
    inicio = _agora() - timedelta(hours=3)
    pre = await _ok(await client.post("/api/prescricoes/", headers=h_med, json={
        "residente_id": residente_id, "medicamento_id": med_id, "prescritor_nome": "Dra Externa",
        "prescritor_categoria": "medico", "dose": "1", "unidade": "comprimido", "via": "oral",
        "inicio": inicio.astimezone(ZoneInfo("America/Sao_Paulo")).date().isoformat()}), 201)
    await _ok(await client.post(f"/api/prescricoes/{pre['id']}/ativar", headers=h_med, json={
        "horarios": ["12:01"], "timezone": "UTC", "vigencia_inicio": inicio.isoformat()}))
    dose = (await db.scalars(select(m.DosePrevista).where(m.DosePrevista.prescricao_id == pre["id"])
                             .order_by(m.DosePrevista.previsto_em))).first()
    dose.previsto_em = _agora() - timedelta(hours=1)
    await db.commit()
    r = await client.post("/api/administracoes/", headers=h_reg, json={
        "dose_prevista_id": dose.id, "resultado": resultado, "ocorrido_em": _agora().isoformat(), "justificativa": motivo})
    assert r.status_code == 201, r.text
    return r.json()


def test_passagem_traz_sinal_alterado_e_dose_recusada(passagem_db):
    async def op(client, db):
        ilpi, hg, ala_b, x = await _cenario(client, db)
        await _limites(db, ilpi.id)
        db.add(m.SinalVital(residente_id=x["hilda"].id, ilpi_id=ilpi.id, temperatura=38.5, data=_agora() - timedelta(minutes=5)))
        await db.commit()
        farmacia = await _create_ilpi_user(db, ilpi, profile_key="farm", nome="Farmácia", permissions=MEDICACAO)
        await db.commit()
        h_med = _headers(farmacia, ilpi_id=ilpi.id)
        _, h_ju, _ = await _institucional(db, ilpi, "enfermagem")
        _, h_ana, _ = await _institucional(db, ilpi, "cuidador")
        await _ok(await client.post("/api/plantoes/iniciar", headers=h_ju, json={"area_ids": [ala_b["id"]]}), 201)

        med = await _ok(await client.post("/api/medicamentos/", headers=h_med, json={"nome": "Medicamento Sintetico", "unidade": "comprimido"}), 201)
        recusada = await _recusar(client, db, h_med, h_ju, x["hilda"].id, med["id"])
        fora = await _recusar(client, db, h_med, h_ju, x["joao"].id, med["id"], resultado="omitida", motivo="Em consulta externa")

        previa = await _ok(await client.get(f"{URL}/previa", headers=h_ju))
        sinal = [i for i in previa["itens"] if i.get("regra") == "sinal_vital_alterado"]
        assert len(sinal) == 1 and "Temperatura 38,5 °C" in sinal[0]["titulo"], sinal
        doses = [i for i in previa["itens"] if i.get("regra") == "dose_nao_administrada"]
        assert [i["referencia_id"] for i in doses] == [recusada["id"]], "João está fora da Ala B"
        assert fora["id"] not in {i.get("referencia_id") for i in previa["itens"]}
        d = doses[0]
        assert (d["origem"], d["residente_nome"]) == ("atividade", "Hilda Sintetica")
        # Revalidação 16/12 (falha 9): com a unidade ("cp", "comprimido").
        assert d["titulo"] == "Dose recusada: Medicamento Sintetico 1 comprimido (Recusou, disse estar enjoada)"
        # A intercorrência aberta continua entrando como antes.
        assert ("intercorrencia", x["leve"].id) in {(i["origem"], i["referencia_id"]) for i in previa["itens"]}

        [entregue] = await _ok(await client.post(URL + "/", headers=h_ju, json={"observacoes": []}), 201)
        item = next(i for i in entregue["itens"] if i.get("regra") == "dose_nao_administrada")
        assert item["situacao_atual"] is None, "fato registrado: nem aberto nem resolvido"

        # Quem recebe sem leitura de medicação não vê a dose (#131); o restante segue.
        [recebida_ana] = await _ok(await client.get(URL + "/", headers=h_ana))
        assert not [i for i in recebida_ana["itens"] if i.get("regra") == "dose_nao_administrada"]

        # O registro é estornado depois: a passagem mostra "estornado".
        enf2 = await _create_ilpi_user(db, ilpi, profile_key="enf2", nome="Enfermeira 2", permissions={
            "passagem_plantao:ler", "plantao:ler", "administracoes:ler", "administracoes:corrigir", "residentes:ler"})
        await db.commit()
        h_enf2 = _headers(enf2, ilpi_id=ilpi.id)
        r = await client.post(f"/api/administracoes/{recusada['id']}/estornar", headers=h_enf2,
                              json={"motivo": "Registrada no residente errado"})
        assert r.status_code == 200, r.text
        [pendente] = await _ok(await client.get(URL + "/", headers=h_enf2))
        item = next(i for i in pendente["itens"] if i.get("regra") == "dose_nao_administrada")
        assert item["situacao_atual"] == "estornado"
        # Anulada, a dose volta a ficar sem registro; a prévia diz qual é o remédio (duas doses
        # do mesmo horário não parecem a mesma).
        previa = await _ok(await client.get(f"{URL}/previa", headers=h_ju))
        sem_registro = [i["titulo"] for i in previa["itens"] if i.get("regra") == "medicacao"]
        assert sem_registro == ["Dose de medicação sem registro: Medicamento Sintetico 1 comprimido"], sem_registro
    asyncio.run(_client(passagem_db, op))
