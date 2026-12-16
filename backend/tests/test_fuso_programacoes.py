"""Revalidação 16/12 (E1.1, E3.7): programações antigas gravadas em UTC.

Na homologação, programações criadas antes do E1.1 têm ``timezone = 'UTC'`` com a
ILPI em ``America/Sao_Paulo``; a geração seguia criando "08:00" às 08:00Z (05:00
em Brasília). Aqui: a trava impede gravar programação com fuso diferente do da
ILPI; o script corrige as antigas (simulação primeiro, auditado, sem apagar
histórico, sem tocar em item registrado, idempotente) e a geração diária de
uma programação antiga não é bloqueada pela trava.
"""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, update

from src.application.tempo import FusoDivergenteError
from src.infrastructure import models as m
from src.scripts import corrigir_fuso_programacoes as script

from .test_d2_rotina import (C5_KEYS, D2_ALL, PAIS6, _create_funcionario, _create_ilpi_user, _create_residente,
                             _headers, _new_id, _new_institution, _prog_payload, _setup_pais_vigente, _with_client,
                             rotina_db)  # noqa: F401 (fixture)

SP = ZoneInfo("America/Sao_Paulo")
UTC = ZoneInfo("UTC")
MOTIVO = "Correção técnica do fuso: programação gravada em UTC antes do E1.1"


async def _cenario_legado(client, db):
    """ILPI em UTC cria as programações; depois o fuso da ILPI vira São Paulo (estado da homologação)."""
    ilpi = _new_institution()
    ilpi.fuso_horario = "UTC"
    user = await _create_ilpi_user(db, ilpi, permissions=PAIS6 | D2_ALL | C5_KEYS)
    rev = await _create_funcionario(db, ilpi)
    res = await _create_residente(db, ilpi.id, nome="Maria Fuso")
    await db.commit()
    h = _headers(user, ilpi_id=ilpi.id)
    pid, iid = await _setup_pais_vigente(client, h, res.id, rev.id, db=db)
    r = await client.post("/api/programacoes-cuidado/", json=_prog_payload(pid, iid), headers=h)
    assert r.status_code == 201, r.text
    med = await client.post("/api/medicamentos/", json={"nome": "Losartana 50 mg", "unidade": "comprimido"}, headers=h)
    assert med.status_code == 201, med.text
    pre = await client.post("/api/prescricoes/", headers=h, json={
        "residente_id": res.id, "medicamento_id": med.json()["id"], "prescritor_nome": "Dra Fuso",
        "prescritor_categoria": "medico", "dose": "1", "unidade": "comprimido", "via": "oral",
        "inicio": (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()})
    assert pre.status_code == 201, pre.text
    r = await client.post(f"/api/prescricoes/{pre.json()['id']}/ativar", headers=h, json={
        "horarios": ["08:00"], "vigencia_inicio": datetime.now(timezone.utc).isoformat()})
    assert r.status_code == 200, r.text
    await db.execute(update(m.Instituicao).where(m.Instituicao.id == ilpi.id).values(fuso_horario="America/Sao_Paulo"))
    await db.commit()
    return ilpi, user, h


def _hora(instante, fuso):
    instante = instante if instante.tzinfo else instante.replace(tzinfo=timezone.utc)
    return instante.astimezone(fuso).strftime("%H:%M")


def test_trava_impede_programacao_com_fuso_diferente_do_da_ilpi(rotina_db):
    async def op(client, db):
        ilpi, user, _ = await _cenario_legado(client, db)
        ilpi_id = ilpi.id
        prog = (await db.scalars(select(m.ProgramacaoCuidado).where(m.ProgramacaoCuidado.ilpi_id == ilpi_id))).one()
        dados = {c.key: getattr(prog, c.key) for c in m.ProgramacaoCuidado.__table__.columns
                 if c.key not in ("id", "created_at", "lock_version")}
        db.add(m.ProgramacaoCuidado(**{**dados, "id": _new_id(), "timezone": "UTC"}))
        with pytest.raises(FusoDivergenteError):
            await db.flush()
        await db.rollback()

        # Trocar o fuso de uma programação para outro que não o da ILPI também é barrado.
        prog = (await db.scalars(select(m.ProgramacaoMedicacao).where(m.ProgramacaoMedicacao.ilpi_id == ilpi_id))).one()
        prog.timezone = "America/Manaus"
        with pytest.raises(FusoDivergenteError):
            await db.flush()
        await db.rollback()
    asyncio.run(_with_client(rotina_db, op))


def test_geracao_diaria_da_programacao_antiga_nao_e_bloqueada(rotina_db):
    async def op(client, db):
        ilpi, _, h = await _cenario_legado(client, db)
        prog = (await db.scalars(select(m.ProgramacaoCuidado).where(m.ProgramacaoCuidado.ilpi_id == ilpi.id))).one()
        perto = datetime.now(timezone.utc) + timedelta(hours=1)
        await db.execute(update(m.ProgramacaoCuidado).where(m.ProgramacaoCuidado.id == prog.id).values(cobertura_ate=perto))
        await db.commit()
        r = await client.get("/api/plantao/", headers=h)
        assert r.status_code == 200, r.text
        await db.refresh(prog)
        assert prog.timezone == "UTC"
        cobertura = prog.cobertura_ate if prog.cobertura_ate.tzinfo else prog.cobertura_ate.replace(tzinfo=timezone.utc)
        assert cobertura > perto + timedelta(days=1)
    asyncio.run(_with_client(rotina_db, op))


def test_script_simula_corrige_audita_e_e_idempotente(rotina_db):
    async def op(client, db):
        ilpi, user, _ = await _cenario_legado(client, db)
        agora = datetime.now(timezone.utc)

        planos = await script.planejar(db, agora, ilpi.id)
        assert len(planos) == 1 and planos[0].fuso == "America/Sao_Paulo"
        correcoes = {c.modulo: c for c in planos[0].correcoes}
        assert set(correcoes) == {"medicacao", "cuidado"}
        for correcao in correcoes.values():
            assert correcao.fuso_gravado == "UTC"
            assert correcao.gerar and correcao.cancelar
            # O que sai é o horário lido em UTC; o que entra é o mesmo horário lido em São Paulo.
            assert {_hora(p, UTC) for _, p in correcao.cancelar} <= set(correcao.horarios)
            assert {_hora(p, SP) for p in correcao.gerar} <= set(correcao.horarios)
            assert all(p >= agora for p in correcao.gerar)
        texto = script.relatorio(planos)
        assert "Maria Fuso" in texto and "Losartana 50 mg" in texto and "Banho assistido" in texto

        # Simulação não grava nada.
        assert (await db.scalars(select(m.ProgramacaoMedicacao.timezone).where(
            m.ProgramacaoMedicacao.ilpi_id == ilpi.id))).one() == "UTC"
        assert await db.scalar(select(func.count()).select_from(m.Auditoria).where(
            m.Auditoria.acao.like("%corrigir_fuso"))) == 0

        with pytest.raises(SystemExit):
            await script.aplicar(db, planos[0], user.email, "   ", agora)
        assert await script.aplicar(db, planos[0], user.email, MOTIVO, agora) == 2

        for modulo, modelo_prog, modelo_item in (("medicacao", m.ProgramacaoMedicacao, m.DosePrevista),
                                                 ("cuidado", m.ProgramacaoCuidado, m.OcorrenciaCuidado)):
            correcao = correcoes[modulo]
            prog = await db.get(modelo_prog, correcao.programacao_id, populate_existing=True)
            assert prog.timezone == "America/Sao_Paulo"
            cancelados = (await db.scalars(select(modelo_item).where(
                modelo_item.id.in_([i for i, _ in correcao.cancelar])).execution_options(populate_existing=True))).all()
            assert len(cancelados) == len(correcao.cancelar)
            assert all(c.situacao == "cancelada" and c.motivo_cancelamento == MOTIVO and c.cancelado_por == user.id
                       for c in cancelados)
            futuros = (await db.scalars(select(modelo_item.previsto_em).where(
                modelo_item.programacao_id == prog.id, modelo_item.situacao == "prevista"))).all()
            futuros = [p if p.tzinfo else p.replace(tzinfo=timezone.utc) for p in futuros]
            assert {_hora(p, SP) for p in futuros if p >= agora} <= set(correcao.horarios)
            auditoria = (await db.scalars(select(m.Auditoria).where(
                m.Auditoria.acao == f"{modelo_prog.__tablename__}.corrigir_fuso"))).all()
            assert len(auditoria) == 1 and auditoria[0].usuario_id == user.id
            depois = json.loads(auditoria[0].valores_posteriores)
            assert depois["motivo"] == MOTIVO and depois["timezone"] == "America/Sao_Paulo"
            assert json.loads(auditoria[0].valores_anteriores)["timezone"] == "UTC"
            assert await db.scalar(select(func.count()).select_from(m.Auditoria).where(
                m.Auditoria.acao == f"{modelo_item.__tablename__}.cancelar",
                m.Auditoria.usuario_id == user.id)) == len(correcao.cancelar)

        # Idempotente: nada mais a corrigir.
        de_novo = await script.planejar(db, datetime.now(timezone.utc), ilpi.id)
        assert de_novo[0].correcoes == []
    asyncio.run(_with_client(rotina_db, op))


def test_item_registrado_nunca_muda_e_horario_corrigido_nao_duplica():
    """Dose das "08:00" gravada às 08:00Z (05:00 local) e já dada: fica como está e
    o horário corrigido (11:00Z) não é gerado, para não haver duas doses."""
    agora = datetime(2026, 12, 16, 5, 30, tzinfo=timezone.utc)       # 02:30 em Brasília
    dada = datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc)         # "08:00" lida em UTC
    livre = datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc)
    antiga = datetime(2026, 12, 15, 2, 0, tzinfo=timezone.utc)       # passada também no horário corrigido
    certa = datetime(2026, 12, 17, 11, 0, tzinfo=timezone.utc)       # já no horário certo
    alvos = {datetime(2026, 12, 16, 11, 0, tzinfo=timezone.utc), certa,
             datetime(2026, 12, 18, 11, 0, tzinfo=timezone.utc)}
    from src.application import medicacao as med
    correcao = script.Correcao("medicacao", "p", "Maria", "Losartana", "UTC", ["08:00"])
    script._classificar(correcao, [("dada", dada, "prevista", True), ("livre", livre, "prevista", False),
                                   ("antiga", antiga, "prevista", False), ("certa", certa, "prevista", False),
                                   ("cancelada", datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc), "cancelada", False)],
                        alvos, UTC, SP, agora, med._local_time)
    assert correcao.registrados_futuros == [("dada", dada)]
    assert correcao.cancelar == [("livre", livre)]
    assert correcao.passados == 1 and correcao.mantidos == 1
    assert correcao.gerar == [datetime(2026, 12, 18, 11, 0, tzinfo=timezone.utc)]
