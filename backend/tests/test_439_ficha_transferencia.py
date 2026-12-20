"""#439 (Fase B, S4.2a): ficha de transferência hospitalar e pausa na internação.

Ficha: um agregado só de leitura com a chave própria ``ficha_transferencia:emitir``
(o cuidador emite sem ler prescrições nem familiares). Alergia inativa,
prescrição suspensa e sinal vital estornado não aparecem; seção vazia volta com
aviso; 403 sem a chave; 404 em outra ILPI; uma linha de auditoria por emissão,
sem valor clínico.

Pausa (DECISOES_PO 18/12): com ausência ``hospitalizacao`` em andamento, dose e
cuidado previstos dentro da internação não viram "sem registro", não aparecem
no plantão e voltam marcados como pausados nas listas. Nada é cancelado; no
retorno, o que é previsto depois volta a valer.
"""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from src.infrastructure import models as m
from .banco_modelo import migrar_de_modelo
from .test_c5_medicacao_migration import _connection, _migrate, _url, c5_migration_db  # noqa: F401
from .test_d4_prontuario import (  # noqa: F401
    _create_ilpi_user, _create_platform_user, _create_residente, _headers, _new_id, _new_inst, _seed_ausencia,
    _seed_grau, _seed_medicacao_prescricao, _with_client, prontuario_db,
)

EMITIR = "ficha_transferencia:emitir"
FICHA = "/api/residentes/{}/ficha-transferencia"
SO_FICHA = {EMITIR}
PLANTAO = {"alertas:ler", "plantao:ler", "administracoes:ler", "residentes:ler", "doses_previstas:ler",
           "ocorrencias:ler"}


def _agora():
    return datetime.now(timezone.utc)


async def _programacao(db, ilpi_id, res_id, presc_id, user_id, horarios=("08:00",)):
    # Programacao cancelada: a dose semeada vale por si e o horizonte nao materializa outras.
    prog = m.ProgramacaoMedicacao(id=_new_id(), ilpi_id=ilpi_id, residente_id=res_id, prescricao_id=presc_id,
                                  horarios=list(horarios), timezone="America/Sao_Paulo",
                                  vigencia_inicio=_agora() - timedelta(days=2), situacao="ativa", autor_id=user_id)
    db.add(prog)
    await db.flush()
    return prog


async def _dose(db, ilpi_id, res_id, presc_id, prog_id, quando):
    dose = m.DosePrevista(id=_new_id(), ilpi_id=ilpi_id, residente_id=res_id, prescricao_id=presc_id,
                          programacao_id=prog_id, previsto_em=quando, situacao="prevista")
    db.add(dose)
    await db.flush()
    return dose


async def _ocorrencia(db, ilpi_id, res_id, user_id, quando):
    pais = m.PlanoCuidados(id=_new_id(), residente_id=res_id, ilpi_id=ilpi_id, versao=1, objetivos="obj",
                           data_inicial=date(2026, 1, 1), situacao="aprovado", autor_id=user_id, aprovado_em=_agora())
    db.add(pais)
    await db.flush()
    interv = m.PaisIntervencao(id=_new_id(), ilpi_id=ilpi_id, plano_id=pais.id, descricao="Banho", situacao="ativa")
    db.add(interv)
    await db.flush()
    prog = m.ProgramacaoCuidado(id=_new_id(), ilpi_id=ilpi_id, residente_id=res_id, plano_id=pais.id,
                                intervencao_id=interv.id, autor_id=user_id, horarios=["08:00"],
                                timezone="America/Sao_Paulo", vigencia_inicio=_agora() - timedelta(days=2),
                                situacao="cancelada")
    db.add(prog)
    await db.flush()
    oc = m.OcorrenciaCuidado(id=_new_id(), ilpi_id=ilpi_id, residente_id=res_id, plano_id=pais.id,
                             intervencao_id=interv.id, programacao_id=prog.id, previsto_em=quando, situacao="prevista")
    db.add(oc)
    await db.flush()
    return oc


def _valores(linha) -> dict:
    v = linha.valores_posteriores
    return json.loads(v) if isinstance(v, str) else v


async def _auditorias(db, residente_id):
    return (await db.scalars(select(m.Auditoria).where(
        m.Auditoria.acao == "ficha_transferencia.emitida", m.Auditoria.registro_id == residente_id))).all()


# ---------------------------------------------------------------- ficha


def test_cuidador_emite_a_ficha_completa_sem_as_chaves_de_cada_secao(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        ilpi.nome_fantasia, ilpi.telefone, ilpi.endereco = "Lar Sintético", "(19) 3333-0000", "Rua das Flores, 10"
        ilpi.municipio, ilpi.uf = "Campinas", "SP"
        cuidador = await _create_ilpi_user(db, ilpi, permissions=SO_FICHA, profile_key="cuidador")
        res = await _create_residente(db, ilpi.id, nome="Maria Sintética")
        res.cpf, res.cns, res.nome_social, res.situacao = "000.000.000-00", "700000000000000", "Dona Maria", "Ativo"
        await _seed_grau(db, ilpi.id, res.id, classificacao="Grau I", situacao="revogado", confirmado_por=cuidador.id)
        await _seed_grau(db, ilpi.id, res.id, classificacao="Grau II", confirmado_por=cuidador.id)
        db.add_all([
            m.AlergiaResidente(id=_new_id(), ilpi_id=ilpi.id, residente_id=res.id, tipo="medicamento",
                               substancia="Dipirona", gravidade="grave", reacao="Edema", autor_id=cuidador.id),
            m.AlergiaResidente(id=_new_id(), ilpi_id=ilpi.id, residente_id=res.id, tipo="alimento",
                               substancia="Camarão", gravidade="leve", autor_id=cuidador.id,
                               inativada_em=_agora(), inativada_por=cuidador.id, motivo_inativacao="descartada"),
        ])
        _, fixa = await _seed_medicacao_prescricao(db, ilpi.id, res.id, cuidador.id)
        fixa.medicamento_snapshot, fixa.unidade = {"nome": "Losartana", "concentracao": "50 mg"}, "comprimido"
        await _programacao(db, ilpi.id, res.id, fixa.id, cuidador.id, horarios=("20:00", "08:00"))
        _, sos = await _seed_medicacao_prescricao(db, ilpi.id, res.id, cuidador.id)
        sos.medicamento_snapshot, sos.tipo_posologia = {"nome": "Paracetamol"}, "se_necessario"
        sos.sos_indicacao, sos.sos_intervalo_minimo_min, sos.sos_max_doses_24h = "Dor ou febre", 360, 4
        _, suspensa = await _seed_medicacao_prescricao(db, ilpi.id, res.id, cuidador.id, situacao="suspensa")
        suspensa.medicamento_snapshot = {"nome": "Suspensa X"}
        # O helper usa date.today() do relógio da máquina; a ficha filtra pelo dia local da ILPI.
        # Entre 00:00 e 03:00 UTC o dia da máquina (UTC) já é amanhã em São Paulo: fixar ontem local.
        ontem_local = (_agora().astimezone(ZoneInfo("America/Sao_Paulo")) - timedelta(days=1)).date()
        fixa.inicio = sos.inicio = suspensa.inicio = ontem_local
        antigo, recente = _agora() - timedelta(days=2), _agora() - timedelta(hours=3)
        db.add_all([
            m.SinalVital(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, temperatura=36.4, data=antigo,
                         profissional="Enf"),
            m.SinalVital(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, temperatura=37.8, saturacao=94,
                         data=recente, profissional="Enf"),
            m.SinalVital(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, temperatura=41.0, data=_agora(),
                         profissional="Enf", estornado_em=_agora(), estornado_por=cuidador.id, motivo_estorno="erro"),
        ])
        filha = m.Familiar(id=_new_id(), residente_id=res.id, ilpi_id=ilpi.id, nome="Ana Filha", parentesco="Filha",
                           telefone="(19) 99999-0000")
        db.add(filha)
        await db.flush()
        db.add(m.RepresentacaoLegal(id=_new_id(), ilpi_id=ilpi.id, residente_id=res.id, situacao="tem",
                                    curador_familiar_id=filha.id, criado_por=cuidador.id))
        medico = m.Funcionario(id=_new_id(), ilpi_id=ilpi.id, nome="Dra. Sintética", conselho_profissional="CRM",
                               numero_conselho="12345", uf_conselho="SP", telefone="(19) 98888-0000", situacao="ativo")
        db.add(medico)
        await db.flush()
        db.add(m.ResidenteMedico(id=_new_id(), ilpi_id=ilpi.id, residente_id=res.id, funcionario_id=medico.id,
                                 situacao="ativo", criado_por=cuidador.id))
        await db.commit()

        r = await client.get(FICHA.format(res.id), headers=_headers(cuidador, ilpi_id=ilpi.id))
        assert r.status_code == 200, r.text
        f = r.json()
        assert f["identificacao"] == {"nome": "Maria Sintética", "nome_social": "Dona Maria",
                                      "data_nascimento": "1940-05-01", "cns": "700000000000000",
                                      "cpf": "000.000.000-00", "internado_desde": None}
        assert [g["classificacao"] for g in f["grau"]["itens"]] == ["Grau II"]
        assert [a["substancia"] for a in f["alergias"]["itens"]] == ["Dipirona"]
        assert f["alergias"]["itens"][0]["gravidade"] == "grave" and f["alergias"]["aviso"] is None
        presc = {p["medicamento"]: p for p in f["prescricoes"]["itens"]}
        assert set(presc) == {"Losartana 50 mg", "Paracetamol"}
        assert presc["Losartana 50 mg"]["horarios"] == ["08:00", "20:00"]
        assert presc["Losartana 50 mg"]["posologia"] == "08:00, 20:00"
        assert presc["Paracetamol"]["posologia"] == "Se necessário, intervalo mínimo 6 h, até 4 em 24 h"
        assert presc["Paracetamol"]["sos_indicacao"] == "Dor ou febre" and presc["Paracetamol"]["horarios"] == []
        temperaturas = [s["temperatura"] for s in f["sinais_vitais"]["itens"]]
        assert temperaturas == [37.8, 36.4]  # mais recente primeiro; o estornado (41,0) fica fora
        assert f["familiares"]["itens"] == [{"nome": "Ana Filha", "parentesco": "Filha", "telefone": "(19) 99999-0000"}]
        assert f["curador"]["itens"][0]["nome"] == "Ana Filha"
        assert f["medico"]["itens"] == [{"nome": "Dra. Sintética", "conselho": "CRM 12345/SP",
                                         "telefone": "(19) 98888-0000"}]
        assert f["ilpi"] == {"nome": "Lar Sintético", "telefone": "(19) 3333-0000",
                             "endereco": "Rua das Flores, 10, Campinas - SP"}
        assert f["emitida_por"] == cuidador.nome and f["emitida_em"]

        # Uma linha por emissão, sem valor clínico (nem substância, nem medicamento, nem temperatura).
        linhas = await _auditorias(db, res.id)
        assert len(linhas) == 1
        assert linhas[0].usuario_id == cuidador.id and linhas[0].ilpi_id == ilpi.id
        gravado = json.dumps(_valores(linhas[0]), ensure_ascii=False)
        for clinico in ("Dipirona", "Losartana", "Paracetamol", "37.8", "Ana Filha", "Grau II"):
            assert clinico not in gravado
        assert _valores(linhas[0])["vazias"] == []
        assert (await client.get(FICHA.format(res.id), headers=_headers(cuidador, ilpi_id=ilpi.id))).status_code == 200
        assert len(await _auditorias(db, res.id)) == 2
    asyncio.run(_with_client(prontuario_db, op))


def test_secoes_vazias_voltam_com_aviso_e_internacao_aparece(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        enf = await _create_ilpi_user(db, ilpi, permissions=SO_FICHA, profile_key="enfermagem")
        res = await _create_residente(db, ilpi.id)
        au = await _seed_ausencia(db, ilpi.id, res.id, enf.id, when=_agora() - timedelta(hours=5))
        await db.commit()
        f = (await client.get(FICHA.format(res.id), headers=_headers(enf, ilpi_id=ilpi.id))).json()
        assert f["identificacao"]["internado_desde"] is not None
        assert au.data_fim is None
        for secao, aviso in (("grau", "Sem grau de dependência registrado"), ("alergias", "Sem alergia registrada"),
                             ("prescricoes", "Sem prescrição ativa"), ("sinais_vitais", "Sem sinais vitais registrados"),
                             ("familiares", "Sem familiar cadastrado"), ("curador", "Sem curador registrado"),
                             ("medico", "Sem médico que acompanha registrado")):
            assert f[secao] == {"itens": [], "aviso": aviso}, secao
        linha = (await _auditorias(db, res.id))[0]
        assert set(_valores(linha)["vazias"]) == {"grau", "alergias", "prescricoes", "sinais_vitais",
                                                           "familiares", "curador", "medico"}
    asyncio.run(_with_client(prontuario_db, op))


def test_sem_chave_403_outra_ilpi_404_medico_sem_vinculo_403_platform_403(prontuario_db):
    async def op(client, db):
        ilpi, outra = _new_inst(), _new_inst("Outra ILPI")
        sem = await _create_ilpi_user(db, ilpi, permissions={"residentes:ler", "prescricoes:ler"})
        com = await _create_ilpi_user(db, ilpi, permissions=SO_FICHA, profile_key="enfermagem")
        medico = await _create_ilpi_user(db, ilpi, permissions=SO_FICHA, profile_key="medico")
        de_fora = await _create_ilpi_user(db, outra, permissions=SO_FICHA, profile_key="enfermagem")
        platform = await _create_platform_user(db)
        res = await _create_residente(db, ilpi.id)
        await db.commit()
        url = FICHA.format(res.id)
        assert (await client.get(url, headers=_headers(sem, ilpi_id=ilpi.id))).status_code == 403
        assert (await client.get(url, headers=_headers(de_fora, ilpi_id=outra.id))).status_code == 404
        assert (await client.get(FICHA.format(_new_id()), headers=_headers(com, ilpi_id=ilpi.id))).status_code == 404
        assert (await client.get(url, headers=_headers(medico, ilpi_id=ilpi.id))).status_code == 403
        assert (await client.get(url, headers=_headers(platform, scope="global"))).status_code == 403
        assert await _auditorias(db, res.id) == []
        assert (await client.get(url, headers=_headers(com, ilpi_id=ilpi.id))).status_code == 200
    asyncio.run(_with_client(prontuario_db, op))


def test_ficha_lista_so_medico_com_vinculo_e_funcionario_ativos(prontuario_db):
    async def op(client, db):
        ilpi = _new_inst()
        enf = await _create_ilpi_user(db, ilpi, permissions=SO_FICHA, profile_key="enfermagem")
        res = await _create_residente(db, ilpi.id)
        for nome, situacao in (("Dr. Ativo", "ativo"), ("Dr. Afastado", "afastado"), ("Dr. Inativo", "inativo")):
            func = m.Funcionario(id=_new_id(), ilpi_id=ilpi.id, nome=nome, situacao=situacao)
            db.add(func)
            await db.flush()
            # O vínculo segue ativo nos três: quem decide é a situação do funcionário.
            db.add(m.ResidenteMedico(id=_new_id(), ilpi_id=ilpi.id, residente_id=res.id, funcionario_id=func.id,
                                     situacao="ativo", criado_por=enf.id))
        await db.commit()
        f = (await client.get(FICHA.format(res.id), headers=_headers(enf, ilpi_id=ilpi.id))).json()
        assert [x["nome"] for x in f["medico"]["itens"]] == ["Dr. Ativo"]
        assert f["medico"]["aviso"] is None
    asyncio.run(_with_client(prontuario_db, op))


def test_ficha_lista_so_prescricao_vigente_no_dia_local_da_ilpi(prontuario_db, monkeypatch):
    # 01:30 UTC de 20/12 = 22:30 de 19/12 em São Paulo: "hoje" da ILPI é 19/12, não a data UTC.
    instante = datetime(2026, 12, 20, 1, 30, tzinfo=timezone.utc)

    class _Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return instante.astimezone(tz) if tz else instante.replace(tzinfo=None)

    monkeypatch.setattr("src.application.ficha_transferencia.datetime", _Relogio)

    async def op(client, db):
        ilpi = _new_inst()
        ilpi.fuso_horario = "America/Sao_Paulo"
        enf = await _create_ilpi_user(db, ilpi, permissions=SO_FICHA, profile_key="enfermagem")
        res = await _create_residente(db, ilpi.id)
        for nome, inicio, termino in (
            ("Termina hoje local", date(2026, 12, 1), date(2026, 12, 19)),  # fora se usasse a data UTC
            ("Sem término", date(2026, 12, 19), None),
            ("Venceu ontem", date(2026, 12, 1), date(2026, 12, 18)),
            ("Começa amanhã local", date(2026, 12, 20), None),  # dentro se usasse a data UTC
        ):
            _, presc = await _seed_medicacao_prescricao(db, ilpi.id, res.id, enf.id)
            presc.medicamento_snapshot, presc.inicio, presc.termino = {"nome": nome}, inicio, termino
        await db.commit()
        f = (await client.get(FICHA.format(res.id), headers=_headers(enf, ilpi_id=ilpi.id))).json()
        assert {p["medicamento"] for p in f["prescricoes"]["itens"]} == {"Termina hoje local", "Sem término"}
        assert f["emitida_em"].startswith("2026-12-20T01:30")
    asyncio.run(_with_client(prontuario_db, op))


# ---------------------------------------------------------------- pausa na internação


async def _cenario_pausa(db):
    ilpi = _new_inst()
    enf = await _create_ilpi_user(db, ilpi, permissions=PLANTAO, profile_key="enfermagem")
    res = await _create_residente(db, ilpi.id, nome="Internada")
    res.situacao = "Ativo"
    _, presc = await _seed_medicacao_prescricao(db, ilpi.id, res.id, enf.id)
    prog = await _programacao(db, ilpi.id, res.id, presc.id, enf.id)
    prog.situacao = "cancelada"
    return ilpi, enf, res, presc, prog


def _sem_registro(corpo, regra, residente_id):
    return [a for a in corpo["alertas"] if a["regra"] == regra and a["residente_id"] == residente_id]


def test_internacao_pausa_alerta_e_plantao_de_doses_e_cuidados(prontuario_db):
    async def op(client, db):
        ilpi, enf, res, presc, prog = await _cenario_pausa(db)
        agora = _agora()
        # Previstas 2 h atrás, sem registro; internação começou 3 h atrás.
        dose = await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(hours=2))
        oc = await _ocorrencia(db, ilpi.id, res.id, enf.id, agora - timedelta(hours=2))
        futura = await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora + timedelta(hours=1))
        au = await _seed_ausencia(db, ilpi.id, res.id, enf.id, when=agora - timedelta(hours=3))
        await db.commit()
        h = _headers(enf, ilpi_id=ilpi.id)

        corpo = (await client.get("/api/central-alertas/", headers=h)).json()
        assert _sem_registro(corpo, "doses_sem_registro", res.id) == []
        assert _sem_registro(corpo, "cuidados_sem_registro", res.id) == []
        fila = (await client.get("/api/plantao/", headers=h, params={"residente_id": res.id})).json()
        assert fila == []

        doses = {d["id"]: d for d in (await client.get("/api/doses-previstas/", headers=h,
                                                         params={"residente_id": res.id})).json()}
        # Nada é cancelado: a dose segue prevista e pendente de registro, mas pausada.
        assert doses[dose.id]["situacao"] == "prevista" and doses[dose.id]["pendente"] is True
        assert doses[dose.id]["pausada_internacao"] is True and doses[futura.id]["pausada_internacao"] is True
        ocs = {o["id"]: o for o in (await client.get("/api/ocorrencias-cuidado/", headers=h,
                                                       params={"residente_id": res.id})).json()}
        assert ocs[oc.id]["pausada_internacao"] is True and ocs[oc.id]["situacao"] == "prevista"

        # Retorno: a ausência é encerrada agora. O que caiu dentro da internação segue pausado;
        # o que é previsto depois do retorno volta a valer.
        au.data_fim = agora - timedelta(minutes=30)
        depois = await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(minutes=10))
        await db.commit()
        corpo = (await client.get("/api/central-alertas/", headers=h)).json()
        [alerta] = _sem_registro(corpo, "doses_sem_registro", res.id)
        assert alerta["titulo"].startswith("1 ")
        assert _sem_registro(corpo, "cuidados_sem_registro", res.id) == []
        doses = {d["id"]: d for d in (await client.get("/api/doses-previstas/", headers=h,
                                                         params={"residente_id": res.id})).json()}
        assert doses[dose.id]["pausada_internacao"] is True
        assert doses[depois.id]["pausada_internacao"] is False
        assert doses[futura.id]["pausada_internacao"] is False
        fila = (await client.get("/api/plantao/", headers=h, params={"residente_id": res.id})).json()
        assert [i["registro_id"] for i in fila] == [futura.id]
    asyncio.run(_with_client(prontuario_db, op))


def test_detalhe_de_dose_e_ocorrencia_marca_a_pausa_como_a_lista(prontuario_db):
    async def op(client, db):
        ilpi, enf, res, presc, prog = await _cenario_pausa(db)
        agora = _agora()
        dose = await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(hours=2))
        oc = await _ocorrencia(db, ilpi.id, res.id, enf.id, agora - timedelta(hours=2))
        au = await _seed_ausencia(db, ilpi.id, res.id, enf.id, when=agora - timedelta(hours=3))
        await db.commit()
        h = _headers(enf, ilpi_id=ilpi.id)

        async def detalhe(caminho, item_id):
            r = await client.get(f"/api/{caminho}/{item_id}", headers=h)
            assert r.status_code == 200, r.text
            return r.json()

        async def lista(caminho):
            r = await client.get(f"/api/{caminho}/", headers=h, params={"residente_id": res.id})
            return {x["id"]: x for x in r.json()}

        d, o = await detalhe("doses-previstas", dose.id), await detalhe("ocorrencias-cuidado", oc.id)
        assert d["pausada_internacao"] is True and d["pendente"] is True and d["situacao"] == "prevista"
        assert o["pausada_internacao"] is True and o["pendente"] is True and o["situacao"] == "prevista"
        assert (await lista("doses-previstas"))[dose.id]["pausada_internacao"] is True
        assert (await lista("ocorrencias-cuidado"))[oc.id]["pausada_internacao"] is True

        # Depois do retorno: o que caiu dentro segue pausado; o previsto depois não.
        au.data_fim = agora - timedelta(minutes=30)
        depois = await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(minutes=10))
        oc_depois = await _ocorrencia(db, ilpi.id, res.id, enf.id, agora - timedelta(minutes=10))
        await db.commit()
        assert (await detalhe("doses-previstas", dose.id))["pausada_internacao"] is True
        assert (await detalhe("ocorrencias-cuidado", oc.id))["pausada_internacao"] is True
        assert (await detalhe("doses-previstas", depois.id))["pausada_internacao"] is False
        assert (await detalhe("ocorrencias-cuidado", oc_depois.id))["pausada_internacao"] is False
        assert (await lista("doses-previstas"))[depois.id]["pausada_internacao"] is False
        assert (await lista("ocorrencias-cuidado"))[oc_depois.id]["pausada_internacao"] is False
    asyncio.run(_with_client(prontuario_db, op))


def test_dose_anterior_a_internacao_continua_sem_registro_e_saida_temporaria_nao_pausa(prontuario_db):
    async def op(client, db):
        ilpi, enf, res, presc, prog = await _cenario_pausa(db)
        agora = _agora()
        # A dose venceu antes da ida ao hospital: continua "sem registro".
        await _dose(db, ilpi.id, res.id, presc.id, prog.id, agora - timedelta(hours=3))
        await _seed_ausencia(db, ilpi.id, res.id, enf.id, when=agora - timedelta(hours=1))
        await db.commit()
        h = _headers(enf, ilpi_id=ilpi.id)
        assert len(_sem_registro((await client.get("/api/central-alertas/", headers=h)).json(),
                                 "doses_sem_registro", res.id)) == 1

        ilpi2, enf2, res2, presc2, prog2 = await _cenario_pausa(db)
        await _dose(db, ilpi2.id, res2.id, presc2.id, prog2.id, agora - timedelta(hours=2))
        await _seed_ausencia(db, ilpi2.id, res2.id, enf2.id, when=agora - timedelta(hours=3), tipo="saida_temporaria")
        await db.commit()
        h2 = _headers(enf2, ilpi_id=ilpi2.id)
        assert len(_sem_registro((await client.get("/api/central-alertas/", headers=h2)).json(),
                                 "doses_sem_registro", res2.id)) == 1
    asyncio.run(_with_client(prontuario_db, op))


# ---------------------------------------------------------------- migration


def test_migration_concede_a_chave_aos_cinco_perfis_e_o_downgrade_retira(c5_migration_db):
    ref = c5_migration_db
    migrar_de_modelo(_url(ref), "063_motivo_sob_demanda")

    async def chaves(conn):
        linhas = (await conn.execute(text(
            "SELECT pf.chave, pf.ilpi_id FROM perfil_permissoes pp JOIN permissoes p ON p.id = pp.permissao_id "
            "JOIN perfis pf ON pf.id = pp.perfil_id WHERE p.chave = :c"), {"c": EMITIR})).all()
        existe = (await conn.execute(text("SELECT count(*) FROM permissoes WHERE chave = :c"), {"c": EMITIR})).scalar()
        return existe, {c for c, ilpi in linhas if ilpi is None}

    assert asyncio.run(_connection(ref, chaves)) == (0, set())
    _migrate(ref, "upgrade", "064_ficha_transferencia")
    existe, templates = asyncio.run(_connection(ref, chaves))
    assert existe == 1
    assert templates == {"enfermagem", "responsavel_tecnico", "medico", "ilpi_admin", "cuidador"}
    _migrate(ref, "downgrade", "063_motivo_sob_demanda")
    assert asyncio.run(_connection(ref, chaves)) == (0, set())
    _migrate(ref, "upgrade", "064_ficha_transferencia")
    assert asyncio.run(_connection(ref, chaves))[0] == 1
