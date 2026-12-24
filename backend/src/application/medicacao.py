"""C5: catalogo, versoes clinicas e registro documental de doses."""

import re
import unicodedata
from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from . import schemas as s
from .vinculo_medico import exigir_vinculo_medico
from .alergias import normalizar_substancia
from .audit import add_audit
from . import divergencias as dv
from .tempo import fuso_da_ilpi
from .internacao import em_internacao
from .security import (RESOURCE_NOT_FOUND, SecurityContext, allowed_permission_keys, require_ilpi_context,
                       require_permission)


medicamentos_router = APIRouter(prefix="/medicamentos", tags=["medicamentos"], dependencies=[Depends(require_ilpi_context)])
prescricoes_router = APIRouter(prefix="/prescricoes", tags=["prescricoes"], dependencies=[Depends(require_ilpi_context)])
doses_previstas_router = APIRouter(prefix="/doses-previstas", tags=["doses_previstas"], dependencies=[Depends(require_ilpi_context)])
administracoes_router = APIRouter(prefix="/administracoes", tags=["administracoes"], dependencies=[Depends(require_ilpi_context)])


def utcnow():
    return datetime.now(timezone.utc)


def _now_utc():
    return utcnow()


def _utc(value):
    # SQLite drops timezone metadata; all C5 timestamps are persisted in UTC.
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _data(obj):
    return {
        column.key: _utc(value) if isinstance(value, datetime) else value
        for column in obj.__table__.columns
        for value in [getattr(obj, column.key)]
    }


def _fail(message, status=409):
    raise HTTPException(status_code=status, detail={"code": "MEDICACAO_CONFLICT" if status == 409 else "MEDICACAO_INVALID", "message": message})


def _missing():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso nao encontrado"})


@asynccontextmanager
async def _write(db):
    try:
        yield
        await db.commit()
    except (IntegrityError, OperationalError) as exc:
        await db.rollback()
        original = exc.orig
        code = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        text = str(original).lower()
        constraint = getattr(getattr(original, "diag", None), "constraint_name", "") or ""
        unique_conflict = any(name in text or name == constraint for name in (
            "uq_prescricoes_anterior", "uq_programacoes_prescricao", "uq_doses_programacao_horario",
            "uq_administracoes_dose_vigente", "uq_administracoes_substitui",
            "unique constraint failed: prescricoes.anterior_id",
            "unique constraint failed: programacoes_medicacao.prescricao_id",
            "unique constraint failed: doses_previstas.programacao_id, doses_previstas.previsto_em",
            "unique constraint failed: administracoes.dose_prevista_id",
            "unique constraint failed: administracoes.substitui_id",
        ))
        sqlite_code = getattr(original, "sqlite_errorcode", 0) or 0
        lock_conflict = code in {"40001", "40P01", "55P03"} or (sqlite_code & 255) in {5, 6}
        if unique_conflict or lock_conflict:
            _fail("Outra pessoa alterou este registro agora. Recarregue a tela e tente de novo.")
        raise
    except Exception:
        await db.rollback()
        raise


async def _get(db, model, resource_id, context):
    tenant = model.instituicao_id if model is m.Residente else model.ilpi_id
    obj = (await db.execute(select(model).where(model.id == resource_id, tenant == context.ilpi_id).execution_options(populate_existing=True))).scalar_one_or_none()
    if obj is None:
        _missing()
    return obj


async def _lock_prescricao(db, resource_id, context):
    # This UPDATE is the first DML of every clinical transition, on both engines.
    with db.no_autoflush:
        result = await db.execute(
            update(m.Prescricao)
            .where(m.Prescricao.id == resource_id, m.Prescricao.ilpi_id == context.ilpi_id)
            .values(lock_version=m.Prescricao.lock_version + 1)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            _missing()
        return await _get(db, m.Prescricao, resource_id, context)


async def _audit(db, obj, context, request, action, before=None):
    await db.flush()
    add_audit(db, acao=f"{obj.__tablename__}.{action}", entidade=obj.__tablename__, registro_id=obj.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id,
              valores_anteriores=before, valores_posteriores=_data(obj), request=request)


async def _programacao(db, prescricao, context):
    return (await db.execute(select(m.ProgramacaoMedicacao).where(
        m.ProgramacaoMedicacao.prescricao_id == prescricao.id,
        m.ProgramacaoMedicacao.ilpi_id == context.ilpi_id,
    ).execution_options(populate_existing=True))).scalar_one_or_none()


async def _prescricao_response(db, obj, context):
    result = _data(obj)
    programacao = await _programacao(db, obj, context)
    result["programacao"] = _data(programacao) if programacao else None
    # #387 (E2.7, D31): o card mostra o motivo de cada mudanca e a justificativa do alerta.
    if obj.situacao == "substituida":
        result["motivo_substituicao"] = await db.scalar(select(m.Prescricao.motivo_versao).where(
            m.Prescricao.anterior_id == obj.id, m.Prescricao.ilpi_id == context.ilpi_id))
    confirmados = (await db.execute(
        select(m.PrescricaoAlerta.texto, m.PrescricaoAlerta.justificativa, m.PrescricaoAlerta.confirmado_em, m.User.nome)
        .outerjoin(m.User, m.User.id == m.PrescricaoAlerta.confirmado_por)
        .where(m.PrescricaoAlerta.prescricao_id == obj.id, m.PrescricaoAlerta.ilpi_id == context.ilpi_id)
        .order_by(m.PrescricaoAlerta.confirmado_em))).all()
    result["alertas_confirmados"] = [
        {"texto": texto, "justificativa": just, "confirmado_em": em, "confirmado_por_nome": nome}
        for texto, just, em, nome in confirmados]
    if obj.tipo_posologia == "se_necessario":
        result["sos_resumo"] = await _sos_resumo(db, obj, context)
    return result


async def _sos_resumo(db, obj, context) -> dict:
    """#435: ultimo registro, "pode a partir de" e doses dadas nas ultimas 24 h."""
    linhagem = await _linhagem(db, obj, context)
    vigentes = select(m.Administracao.ocorrido_em, m.Administracao.resultado).where(
        m.Administracao.ilpi_id == context.ilpi_id, m.Administracao.prescricao_id.in_(linhagem),
        m.Administracao.estornado_em.is_(None))
    ultimo = (await db.execute(vigentes.order_by(m.Administracao.ocorrido_em.desc()).limit(1))).first()
    dada = (await db.execute(vigentes.where(m.Administracao.resultado == "administrada")
                             .order_by(m.Administracao.ocorrido_em.desc()).limit(1))).first()
    agora = _now_utc()
    em_24h = len((await db.execute(vigentes.where(
        m.Administracao.resultado == "administrada",
        m.Administracao.ocorrido_em > agora - timedelta(hours=24), m.Administracao.ocorrido_em <= agora))).all())
    ultima_dada = _utc(dada[0]) if dada else None
    return {"ultimo_registro_em": _utc(ultimo[0]) if ultimo else None, "ultimo_resultado": ultimo[1] if ultimo else None,
            "ultima_administrada_em": ultima_dada,
            "pode_a_partir_de": ultima_dada + timedelta(minutes=obj.sos_intervalo_minimo_min) if ultima_dada else None,
            "administradas_24h": em_24h}


def _has_administracao():
    return exists().where(
        m.Administracao.dose_prevista_id == m.DosePrevista.id,
        m.Administracao.ilpi_id == m.DosePrevista.ilpi_id,
        m.Administracao.estornado_em.is_(None),
    )


async def _dose_response(db, dose):
    result = _data(dose)
    completed, pausada = (await db.execute(select(
        _has_administracao(), em_internacao(m.DosePrevista)).select_from(m.DosePrevista).where(
        m.DosePrevista.id == dose.id, m.DosePrevista.ilpi_id == dose.ilpi_id))).one()
    # #439: o detalhe marca a pausa como a lista (listar_doses), sem divergir dela.
    result["pausada_internacao"] = bool(pausada)
    result["pendente"] = dose.situacao == "prevista" and not completed
    return result


async def _parents(db, context, residente_id=None, prescricao_id=None, dose_prevista_id=None):
    if residente_id is not None:
        await _get(db, m.Residente, residente_id, context)
    if prescricao_id is not None:
        await _get(db, m.Prescricao, prescricao_id, context)
    if dose_prevista_id is not None:
        await _get(db, m.DosePrevista, dose_prevista_id, context)


async def _prescritor_da_sessao(db, context) -> dict:
    """E2.1 (#381): prescritor e quem prescreve, com o conselho do cadastro dele.

    Nunca o nome digitado: so o Medico prescreve (matriz, E2.0) e o registro aponta
    para ele. Conselho so entra completo (conselho, numero e UF).
    """
    func = (await db.execute(select(m.Funcionario).where(
        m.Funcionario.usuario_id == context.user.id, m.Funcionario.ilpi_id == context.ilpi_id,
        m.Funcionario.situacao == "ativo"))).scalars().first()
    conselho = (func.conselho_profissional, func.numero_conselho, func.uf_conselho) if func else (None, None, None)
    completo = all(conselho)
    return {
        "prescritor_nome": (func.nome if func and func.nome else context.user.nome),
        "prescritor_categoria": (func.profissao if func and func.profissao else context.perfil.nome),
        "prescritor_conselho": conselho[0] if completo else None,
        "prescritor_numero": conselho[1] if completo else None,
        "prescritor_uf": conselho[2].upper() if completo else None,
    }


async def _new_prescricao(db, payload, context, request, anterior=None, motivo=None):
    await _get(db, m.Residente, payload.residente_id, context)
    # E2.2 (#383): o Medico so prescreve para a residente que acompanha.
    await exigir_vinculo_medico(db, context, payload.residente_id, request)
    medicamento = await _get(db, m.Medicamento, payload.medicamento_id, context)
    if medicamento.situacao != "ativo":
        _fail("Medicamento inativo não pode ser prescrito.")
    dados = {**payload.model_dump(), **await _prescritor_da_sessao(db, context)}
    # 062 (#434): no intervalo e no SOS a frequencia e escrita pelo servidor, a partir do tipo.
    if payload.tipo_posologia == "intervalo":
        dados["frequencia"] = f"a cada {payload.intervalo_horas} h"
    elif payload.tipo_posologia == "se_necessario":
        dados["frequencia"] = "se necessário"
    obj = m.Prescricao(**dados, ilpi_id=context.ilpi_id, autor_id=context.user.id,
                       prescritor=dados["prescritor_nome"], situacao="rascunho",
                       anterior_id=anterior, motivo_versao=motivo,
                       medicamento_snapshot={key: getattr(medicamento, key) for key in (
                           "id", "nome", "principio_ativo", "apresentacao", "concentracao", "unidade", "fabricante")})
    db.add(obj)
    await _audit(db, obj, context, request, "criar")
    return obj


def _local_time(day, clock, zone):
    naive = datetime.combine(day, time.fromisoformat(clock))
    candidates = set()
    for fold in (0, 1):
        candidate = naive.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        if candidate.astimezone(zone).replace(tzinfo=None) == naive:
            candidates.add(candidate)
    if len(candidates) != 1:
        _fail("Horario local ambiguo ou inexistente na programacao", 422)
    return candidates.pop()


def _janela(programacao, now, desde=None):
    start = _utc(programacao.cobertura_ate) or max(now, _utc(programacao.vigencia_inicio))
    if desde is not None:
        start = max(start, desde)
    end = now + timedelta(days=7)
    if programacao.vigencia_fim is not None:
        end = min(end, _utc(programacao.vigencia_fim))
    return start, end


def _instantes(programacao, start, end):
    """Instantes UTC dos horários locais da programação em [start, end)."""
    zone = ZoneInfo(programacao.timezone)
    occurrences = []
    day = start.astimezone(zone).date()
    last = end.astimezone(zone).date()
    while day <= last:
        for clock in programacao.horarios:
            instant = _local_time(day, clock, zone)
            if start <= instant < end:
                occurrences.append(instant)
        day += timedelta(days=1)
    return occurrences


async def _materialize(db, prescricao, programacao, context, request, now, desde=None):
    start, end = _janela(programacao, now, desde)
    if end <= start:
        return
    occurrences = _instantes(programacao, start, end)
    # Validate the entire window before inserting any occurrence.
    existing = {_utc(value) for value in (await db.scalars(select(m.DosePrevista.previsto_em).where(
        m.DosePrevista.programacao_id == programacao.id, m.DosePrevista.ilpi_id == context.ilpi_id,
        m.DosePrevista.previsto_em >= start, m.DosePrevista.previsto_em < end))).all()}
    for instant in sorted(occurrences):
        if instant not in existing:
            dose = m.DosePrevista(ilpi_id=context.ilpi_id, residente_id=prescricao.residente_id,
                                  prescricao_id=prescricao.id, programacao_id=programacao.id,
                                  previsto_em=instant, situacao="prevista")
            db.add(dose)
            await _audit(db, dose, context, request, "prever")
    before = _data(programacao)
    programacao.cobertura_ate = end
    await _audit(db, programacao, context, request, "reconciliar", before)


async def garantir_horizonte_doses(db, context, request, limiar):
    """G1: renova o horizonte de doses previstas na leitura do plantao.

    Mesma materializacao do reconciliar manual, mas nunca retroativa (desde=agora):
    lacuna antiga de cobertura nao vira dose "nao administrada" que ninguem viu.
    Independe de quem le: materializar nao exibe dose (#131 segue na projecao).
    Conflito concorrente desfaz so o savepoint daquela prescricao.
    """
    now = _now_utc()
    candidatas = (await db.execute(select(m.ProgramacaoMedicacao).join(
        m.Prescricao, (m.Prescricao.id == m.ProgramacaoMedicacao.prescricao_id)
        & (m.Prescricao.ilpi_id == m.ProgramacaoMedicacao.ilpi_id)).where(
        m.ProgramacaoMedicacao.ilpi_id == context.ilpi_id, m.ProgramacaoMedicacao.situacao == "ativa",
        m.Prescricao.situacao == "ativa",
        # 062 (#434): o SOS nao tem horario; renova-lo so gravaria auditoria vazia a cada leitura.
        m.Prescricao.tipo_posologia != "se_necessario",
        (m.ProgramacaoMedicacao.cobertura_ate.is_(None)) | (m.ProgramacaoMedicacao.cobertura_ate < now + limiar),
    ))).scalars().all()
    renovou = False
    def aberta(programacao):
        start, end = _janela(programacao, now, now)
        return start < end

    for prescricao_id in [p.prescricao_id for p in candidatas if aberta(p)]:
        savepoint = await db.begin_nested()
        try:
            prescricao = await _lock_prescricao(db, prescricao_id, context)
            programacao = await _programacao(db, prescricao, context)
            if (prescricao.situacao != "ativa" or programacao is None or programacao.situacao != "ativa"
                    or not aberta(programacao)):
                await savepoint.rollback()
                continue
            await _materialize(db, prescricao, programacao, context, request, now, desde=now)
            await savepoint.commit()
            renovou = True
        except (IntegrityError, OperationalError, HTTPException):
            await savepoint.rollback()
    return renovou


def _termos(texto):
    """Normaliza (D2) e troca pontuacao por espaco, para casar palavras inteiras."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", normalizar_substancia(texto)).split())


def _contem(a, b):
    return bool(a) and bool(b) and f" {a} " in f" {b} "


async def _alertas(db, obj, medicamento, context):
    """#345: confere o medicamento com as alergias e as outras prescricoes do residente.

    Nao decide nada: devolve avisos. Alergia casa por nome/principio ativo
    normalizados (palavra inteira, nos dois sentidos); nao cobre classe nem
    reatividade cruzada. Duplicidade: outra prescricao ativa ou suspensa do
    residente com o mesmo medicamento, principio ativo ou nome (a versao que esta
    sendo substituida fica de fora); rascunho entra so como informacao.
    """
    alertas = []
    nome, principio = _termos(medicamento.nome), _termos(medicamento.principio_ativo)
    rotulo = medicamento.nome + (f" ({medicamento.principio_ativo})" if medicamento.principio_ativo else "")
    ativas = (await db.scalars(select(m.AlergiaResidente).where(
        m.AlergiaResidente.ilpi_id == context.ilpi_id, m.AlergiaResidente.residente_id == obj.residente_id,
        m.AlergiaResidente.inativada_em.is_(None)).order_by(m.AlergiaResidente.created_at, m.AlergiaResidente.id))).all()
    for alergia in ativas:
        substancia = _termos(alergia.substancia)
        if substancia and any(_contem(substancia, alvo) or _contem(alvo, substancia) for alvo in (nome, principio)):
            alertas.append({"tipo": "alergia", "chave": f"alergia:{alergia.id}", "referencia_id": alergia.id,
                            "texto": f"Alergia registrada a {alergia.substancia} (gravidade: {alergia.gravidade}). "
                                     f"Medicamento: {rotulo}.",
                            "requer_confirmacao": True})
    if not ativas:
        residente = await _get(db, m.Residente, obj.residente_id, context)
        if residente.alergias and residente.alergias.strip():
            alertas.append({"tipo": "alergia_texto_livre", "chave": f"alergia_texto_livre:{residente.id}",
                            "referencia_id": residente.id,
                            "texto": f"Há alergia anotada em texto livre, não estruturada: \"{residente.alergias.strip()}\". "
                                     "Revise e registre as alergias no prontuário.",
                            "requer_confirmacao": True})
    excluir = [obj.id] + ([obj.anterior_id] if obj.anterior_id else [])
    outras = (await db.execute(select(m.Prescricao, m.Medicamento).join(
        m.Medicamento, (m.Medicamento.id == m.Prescricao.medicamento_id) & (m.Medicamento.ilpi_id == m.Prescricao.ilpi_id)).where(
        m.Prescricao.ilpi_id == context.ilpi_id, m.Prescricao.residente_id == obj.residente_id,
        m.Prescricao.situacao.in_(("ativa", "suspensa", "rascunho")), m.Prescricao.id.not_in(excluir),
    ).order_by(m.Prescricao.created_at, m.Prescricao.id))).all()
    for outra, med in outras:
        mesmo = (med.id == medicamento.id or (principio and _termos(med.principio_ativo) == principio)
                 or _termos(med.nome) == nome)
        if not mesmo:
            continue
        vigente = outra.situacao in ("ativa", "suspensa")
        alertas.append({"tipo": "duplicidade", "chave": f"{'duplicidade' if vigente else 'rascunho'}:{outra.id}",
                        "referencia_id": outra.id,
                        "texto": (f"Já existe prescrição {outra.situacao} de {med.nome} para este residente."
                                  if vigente else f"Há um rascunho de prescrição de {med.nome} para este residente (informativo)."),
                        "requer_confirmacao": vigente})
    return alertas


async def _confirmar_alertas(db, obj, medicamento, payload, context, request, now):
    """#345 (D3/D4): havendo alerta, ativar exige confirmacao que cubra exatamente os alertas atuais."""
    # Trava o residente antes de ler alergias e prescricoes: duas ativacoes do
    # mesmo residente, ou uma ativacao e um registro de alergia (que trava a mesma
    # linha), passam uma de cada vez e a segunda ve o que a primeira gravou.
    # Ordem fixa em todos os caminhos: prescricao (UPDATE) -> residente.
    await db.execute(select(m.Residente.id).where(
        m.Residente.id == obj.residente_id, m.Residente.instituicao_id == context.ilpi_id).with_for_update())
    alertas = await _alertas(db, obj, medicamento, context)
    pendentes = {a["chave"]: a for a in alertas if a["requer_confirmacao"]}
    if set(payload.confirmacoes) != set(pendentes):
        raise HTTPException(status_code=409, detail={
            "code": "MEDICACAO_ALERTA_PENDENTE",
            "message": ("Há alerta de alergia ou duplicidade; confira e confirme com justificativa." if pendentes
                        else "Os alertas mudaram e não há mais o que confirmar; envie de novo sem confirmação."),
            "alertas": alertas})
    if not pendentes:
        return
    if "prescricoes:confirmar_alerta" not in await allowed_permission_keys(db, context):
        raise HTTPException(status_code=403, detail={
            "code": "PERMISSION_DENIED", "message": "Sem permissão para confirmar alerta de prescrição."})
    for alerta in pendentes.values():
        registro = m.PrescricaoAlerta(ilpi_id=context.ilpi_id, residente_id=obj.residente_id, prescricao_id=obj.id,
                                      tipo=alerta["tipo"], chave=alerta["chave"], referencia_id=alerta["referencia_id"],
                                      texto=alerta["texto"], justificativa=payload.justificativa_alerta,
                                      confirmado_por=context.user.id, confirmado_em=now)
        db.add(registro)
        await db.flush()
        add_audit(db, acao="prescricoes.confirmar_alerta", entidade=registro.__tablename__, registro_id=registro.id,
                  usuario_id=context.user.id, ilpi_id=context.ilpi_id, valores_posteriores=_data(registro), request=request)


def _horarios_da_posologia(obj, payload) -> list[str]:
    """062 (#434): horarios da programacao conforme o tipo de posologia da prescricao.

    "A cada X horas" vira horarios fixos a partir do primeiro (D9: X divide 24),
    e dai em diante materializacao, janela (048) e divergencias sao as mesmas.
    "Se necessario" nao tem horario: a dose nasce com a administracao (#435).
    """
    if obj.tipo_posologia == "se_necessario":
        if payload.horarios or payload.primeiro_horario is not None:
            _fail("No \"se necessário\" não há horários: a dose é registrada quando for dada.", 422)
        return []
    if obj.tipo_posologia == "intervalo":
        if payload.horarios or payload.primeiro_horario is None:
            _fail("Na posologia \"a cada X horas\", informe só o primeiro horário.", 422)
        hora, minuto = map(int, payload.primeiro_horario.split(":"))
        inicio, passo = hora * 60 + minuto, obj.intervalo_horas * 60
        return sorted(f"{t // 60:02d}:{t % 60:02d}" for t in
                      ((inicio + k * passo) % 1440 for k in range(24 // obj.intervalo_horas)))
    if payload.primeiro_horario is not None or not payload.horarios:
        _fail("Informe ao menos um horário (ex.: 08:00 e 20:00).", 422)
    return sorted(payload.horarios)


async def _activate(db, obj, payload, context, request, now):
    if obj.situacao != "rascunho" or await _programacao(db, obj, context) is not None:
        _fail("Só uma prescrição em rascunho, ainda sem horários, pode ser ativada.")
    horarios = _horarios_da_posologia(obj, payload)
    medicamento = await _get(db, m.Medicamento, obj.medicamento_id, context)
    if medicamento.situacao != "ativo":
        _fail("Medicamento inativo: a prescrição não pode ser ativada.")
    await _confirmar_alertas(db, obj, medicamento, payload, context, request, now)
    # E1.1 (#371): horario fixo e hora local da ILPI; o fuso do payload (navegador) e ignorado.
    zone = await fuso_da_ilpi(db, context.ilpi_id)
    start, end = _utc(payload.vigencia_inicio), _utc(payload.vigencia_fim)
    if start.astimezone(zone).date() < obj.inicio:
        _fail("Vigencia anterior ao inicio da prescricao", 422)
    if obj.termino is not None:
        bound = _local_time(obj.termino + timedelta(days=1), "00:00", zone)
        if start >= bound or (end is not None and end > bound):
            _fail("Vigencia fora das datas da prescricao", 422)
        end = end or bound
    if end is not None and end <= now:
        _fail("Vigencia ja encerrada", 422)
    before = _data(obj)
    obj.situacao, obj.ativado_em, obj.ativado_por = "ativa", now, context.user.id
    programacao = m.ProgramacaoMedicacao(ilpi_id=context.ilpi_id, residente_id=obj.residente_id,
        prescricao_id=obj.id, horarios=horarios, timezone=zone.key,
        vigencia_inicio=start, vigencia_fim=end, situacao="ativa", autor_id=context.user.id)
    db.add(programacao)
    await _audit(db, programacao, context, request, "criar")
    if horarios:
        await _materialize(db, obj, programacao, context, request, now)
    await _audit(db, obj, context, request, "ativar", before)


async def _cancel(db, obj, motivo, context, request, now):
    programacao = await _programacao(db, obj, context)
    if programacao is not None:
        before = _data(programacao)
        programacao.situacao = "cancelada"
        await _audit(db, programacao, context, request, "cancelar", before)
    doses = (await db.scalars(select(m.DosePrevista).where(
        m.DosePrevista.prescricao_id == obj.id, m.DosePrevista.ilpi_id == context.ilpi_id,
        m.DosePrevista.situacao == "prevista", ~_has_administracao(),
    ).execution_options(populate_existing=True))).all()
    for dose in doses:
        before = _data(dose)
        dose.situacao, dose.cancelado_em, dose.cancelado_por = "cancelada", now, context.user.id
        dose.motivo_cancelamento = motivo
        await _audit(db, dose, context, request, "cancelar", before)


async def _validate_fact(db, obj, dose, payload, context, now, historical=False):
    programacao = await _programacao(db, obj, context)
    if programacao is None or obj.ativado_em is None:
        _fail("A prescrição ainda não foi ativada.")
    occurred = _utc(payload.ocorrido_em)
    start, end = _utc(programacao.vigencia_inicio), _utc(programacao.vigencia_fim)
    scheduled = _utc(dose.previsto_em)
    if dose.situacao != "prevista":
        _fail("Dose cancelada não pode receber registro.")
    if occurred > now:
        _fail("Ocorrido em nao pode estar no futuro", 422)
    if occurred < _utc(obj.ativado_em):
        _fail("Registro anterior a ativacao", 422)
    if scheduled < start or occurred < start or (end is not None and (scheduled >= end or occurred >= end)):
        _fail("Dose ou fato fora da vigencia", 422)
    zone = ZoneInfo(programacao.timezone)
    for instant in (scheduled, occurred):
        local_day = instant.astimezone(zone).date()
        if local_day < obj.inicio or (obj.termino is not None and local_day > obj.termino):
            _fail("Dose ou fato fora das datas da prescricao", 422)
    if historical:
        boundaries = [_utc(value) for value in (obj.suspenso_em, obj.substituido_em, obj.encerrado_em) if value is not None]
        if boundaries and occurred >= min(boundaries):
            _fail("Fato fora do periodo historico elegivel", 422)
    elif obj.situacao != "ativa" or programacao.situacao != "ativa" or (end is not None and now >= end):
        _fail("A prescrição não está ativa ou já terminou.")


async def _record(db, dose, payload, context, request, now, substitui_id=None, divergencias=None,
                  justificativa_divergencia=None):
    values = payload.model_dump(exclude={"dose_prevista_id", "justificativa_divergencia", "prescricao_id", "motivo"})
    values["divergencias"], values["justificativa_divergencia"] = divergencias, justificativa_divergencia
    values["ocorrido_em"] = _utc(values["ocorrido_em"])
    obj = m.Administracao(**values, dose_prevista_id=dose.id, ilpi_id=context.ilpi_id,
        residente_id=dose.residente_id, prescricao_id=dose.prescricao_id,
        executor_id=context.user.id, registrado_em=now, substitui_id=substitui_id)
    db.add(obj)
    await _audit(db, obj, context, request, "registrar")
    return obj


@medicamentos_router.get("/", response_model=list[s.C5MedicamentoResponse])
async def listar_medicamentos(skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db), context: SecurityContext = Depends(require_permission("medicamentos:ler"))):
    return [_data(obj) for obj in (await db.scalars(select(m.Medicamento).where(
        m.Medicamento.ilpi_id == context.ilpi_id).order_by(m.Medicamento.nome, m.Medicamento.id).offset(skip).limit(limit))).all()]


@medicamentos_router.get("/{id}", response_model=s.C5MedicamentoResponse)
async def obter_medicamento(id: str, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("medicamentos:ler"))):
    return _data(await _get(db, m.Medicamento, id, context))


MEDICAMENTO_DUPLICADO = "MEDICAMENTO_DUPLICADO"


def _chave_medicamento(nome: str | None, concentracao: str | None) -> str:
    """'Metformina 500 mg' = 'metformina' + '500mg' = 'METFORMINA 500MG'."""
    texto = unicodedata.normalize("NFKD", f"{nome or ''}{concentracao or ''}").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "", texto).lower()


async def _bloquear_medicamento_repetido(db, context, nome, concentracao, ignorar_id=None) -> None:
    """E3.6 (D28): o catálogo não ganha um segundo medicamento com o mesmo nome e
    concentração (o QA cadastrou 'Metformina 500 mg' duas vezes). Os repetidos
    antigos continuam (nada é apagado); só o novo cadastro é recusado."""
    chave = _chave_medicamento(nome, concentracao)
    for outro in (await db.scalars(select(m.Medicamento).where(m.Medicamento.ilpi_id == context.ilpi_id))).all():
        if outro.id != ignorar_id and _chave_medicamento(outro.nome, outro.concentracao) == chave:
            rotulo = " ".join(x for x in (outro.nome, outro.concentracao) if x)
            situacao = " (inativo)" if outro.situacao == "inativo" else ""
            raise HTTPException(status_code=409, detail={"code": MEDICAMENTO_DUPLICADO, "message": (
                f"'{rotulo}'{situacao} já está no catálogo. Use o cadastro existente.")})


@medicamentos_router.post("/", response_model=s.C5MedicamentoResponse, status_code=201)
async def criar_medicamento(payload: s.C5MedicamentoCreate, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("medicamentos:criar"))):
    async with _write(db):
        await _bloquear_medicamento_repetido(db, context, payload.nome, payload.concentracao)
        obj = m.Medicamento(**payload.model_dump(), ilpi_id=context.ilpi_id, autor_id=context.user.id)
        db.add(obj)
        await _audit(db, obj, context, request, "criar")
        result = _data(obj)
    return result


@medicamentos_router.patch("/{id}", response_model=s.C5MedicamentoResponse)
async def atualizar_medicamento(id: str, payload: s.C5MedicamentoPatch, request: Request,
    db: AsyncSession = Depends(get_db), context: SecurityContext = Depends(require_permission("medicamentos:atualizar"))):
    async with _write(db):
        obj = await _get(db, m.Medicamento, id, context)
        mudancas = payload.model_dump(exclude_unset=True)
        if {"nome", "concentracao"} & mudancas.keys():
            await _bloquear_medicamento_repetido(db, context, mudancas.get("nome", obj.nome),
                                                 mudancas.get("concentracao", obj.concentracao), ignorar_id=obj.id)
        before = _data(obj)
        for key, value in mudancas.items():
            setattr(obj, key, value)
        await _audit(db, obj, context, request, "atualizar", before)
        result = _data(obj)
    return result


@prescricoes_router.get("/", response_model=list[s.C5PrescricaoResponse])
async def listar_prescricoes(residente_id: str | None = None, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
    # #437: o Meu Plantao lista so o SOS ativo da ILPI, sem baixar todas as prescricoes.
    situacao: str | None = Query(None, max_length=30),
    tipo_posologia: str | None = Query(None, pattern="^(horarios_fixos|intervalo|se_necessario)$"),
    db: AsyncSession = Depends(get_db), context: SecurityContext = Depends(require_permission("prescricoes:ler"))):
    await _parents(db, context, residente_id=residente_id)
    query = select(m.Prescricao).where(m.Prescricao.ilpi_id == context.ilpi_id)
    if residente_id is not None:
        query = query.where(m.Prescricao.residente_id == residente_id)
    if situacao is not None:
        query = query.where(m.Prescricao.situacao == situacao)
    if tipo_posologia is not None:
        query = query.where(m.Prescricao.tipo_posologia == tipo_posologia)
    objects = (await db.scalars(query.order_by(m.Prescricao.created_at.desc(), m.Prescricao.id).offset(skip).limit(limit))).all()
    return [await _prescricao_response(db, obj, context) for obj in objects]


@prescricoes_router.get("/{id}", response_model=s.C5PrescricaoResponse)
async def obter_prescricao(id: str, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:ler"))):
    return await _prescricao_response(db, await _get(db, m.Prescricao, id, context), context)


@prescricoes_router.post("/", response_model=s.C5PrescricaoResponse, status_code=201)
async def criar_prescricao(payload: s.C5PrescricaoCreate, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:criar"))):
    async with _write(db):
        obj = await _new_prescricao(db, payload, context, request)
        result = await _prescricao_response(db, obj, context)
        result["alertas"] = await _alertas(db, obj, await _get(db, m.Medicamento, obj.medicamento_id, context), context)
    return result


@prescricoes_router.post("/{id}/ativar", response_model=s.C5PrescricaoResponse)
async def ativar_prescricao(id: str, payload: s.C5Ativacao, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:atualizar"))):
    async with _write(db):
        obj = await _lock_prescricao(db, id, context)
        await exigir_vinculo_medico(db, context, obj.residente_id, request)
        await _activate(db, obj, payload, context, request, _now_utc())
        result = await _prescricao_response(db, obj, context)
    return result


@prescricoes_router.post("/{id}/reconciliar", response_model=s.C5PrescricaoResponse)
async def reconciliar_prescricao(id: str, request: Request, payload: s.C5Input | None = None, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:atualizar"))):
    async with _write(db):
        obj = await _lock_prescricao(db, id, context)
        programacao = await _programacao(db, obj, context)
        if obj.situacao != "ativa" or programacao is None or programacao.situacao != "ativa":
            _fail("Só uma prescrição ativa pode ser reconciliada.")
        if obj.tipo_posologia == "se_necessario":
            _fail("Prescrição \"se necessário\" não tem doses programadas para reconciliar.")
        before = _data(obj)
        await _materialize(db, obj, programacao, context, request, _now_utc())
        await _audit(db, obj, context, request, "reconciliar", before)
        result = await _prescricao_response(db, obj, context)
    return result


async def _stop(db, id, payload, context, request, encerramento):
    async with _write(db):
        obj = await _lock_prescricao(db, id, context)
        allowed = {"rascunho", "ativa", "suspensa"} if encerramento else {"ativa"}
        if obj.situacao not in allowed:
            _fail("Essa mudança de situação não é permitida para esta prescrição.")
        before, now = _data(obj), _now_utc()
        if encerramento:
            obj.situacao, obj.encerrado_em, obj.encerrado_por = "encerrada", now, context.user.id
            obj.motivo_encerramento = payload.motivo
        else:
            obj.situacao, obj.suspenso_em, obj.suspenso_por = "suspensa", now, context.user.id
            obj.motivo_suspensao = payload.motivo
        await _cancel(db, obj, payload.motivo, context, request, now)
        await _audit(db, obj, context, request, "encerrar" if encerramento else "suspender", before)
        result = await _prescricao_response(db, obj, context)
    return result


@prescricoes_router.post("/{id}/suspender", response_model=s.C5PrescricaoResponse)
async def suspender_prescricao(id: str, payload: s.C5Motivo, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:atualizar"))):
    return await _stop(db, id, payload, context, request, False)


@prescricoes_router.post("/{id}/encerrar", response_model=s.C5PrescricaoResponse)
async def encerrar_prescricao(id: str, payload: s.C5Motivo, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:atualizar"))):
    return await _stop(db, id, payload, context, request, True)


@prescricoes_router.post("/{id}/substituir", response_model=s.C5PrescricaoResponse, status_code=201)
async def substituir_prescricao(id: str, payload: s.C5Substituicao, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("prescricoes:atualizar"))):
    async with _write(db):
        obj = await _lock_prescricao(db, id, context)
        await _parents(db, context, residente_id=payload.prescricao.residente_id)
        if payload.prescricao.residente_id != obj.residente_id:
            _fail("Nova versao deve pertencer ao mesmo residente", 422)
        successor = await db.scalar(select(m.Prescricao.id).where(
            m.Prescricao.anterior_id == obj.id, m.Prescricao.ilpi_id == context.ilpi_id))
        if obj.situacao not in {"ativa", "suspensa"} or successor is not None:
            _fail("Esta prescrição não pode ser substituída.")
        before, now = _data(obj), _now_utc()
        new = await _new_prescricao(db, payload.prescricao, context, request, obj.id, payload.motivo)
        await _activate(db, new, payload.programacao, context, request, now)
        obj.situacao, obj.substituido_em = "substituida", now
        await _cancel(db, obj, payload.motivo, context, request, now)
        await _audit(db, obj, context, request, "substituir", before)
        result = await _prescricao_response(db, new, context)
    return result


@doses_previstas_router.get("/", response_model=list[s.C5DoseResponse])
async def listar_doses(residente_id: str | None = None, prescricao_id: str | None = None, pendentes: bool | None = None,
    desde: AwareDatetime | None = None, ate: AwareDatetime | None = None,
    skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("doses_previstas:ler"))):
    await _parents(db, context, residente_id, prescricao_id)
    if desde is not None and ate is not None and desde > ate:
        _fail("Intervalo de consulta invalido", 422)
    pending = (m.DosePrevista.situacao == "prevista") & ~_has_administracao()
    # #439: a dose prevista durante a internação continua pendente de registro, mas
    # pausada: a lista mostra "pausada (internação)", não "atrasada".
    query = select(m.DosePrevista, pending.label("pendente"),
                   em_internacao(m.DosePrevista).label("pausada")).where(m.DosePrevista.ilpi_id == context.ilpi_id)
    for key, value in (("residente_id", residente_id), ("prescricao_id", prescricao_id)):
        if value is not None:
            query = query.where(getattr(m.DosePrevista, key) == value)
    if pendentes is not None:
        query = query.where(pending if pendentes else ~pending)
    if desde is not None:
        query = query.where(m.DosePrevista.previsto_em >= _utc(desde))
    if ate is not None:
        query = query.where(m.DosePrevista.previsto_em <= _utc(ate))
    rows = (await db.execute(query.order_by(m.DosePrevista.previsto_em, m.DosePrevista.id).offset(skip).limit(limit))).all()
    return [dict(_data(obj), pendente=bool(pendente), pausada_internacao=bool(pausada))
            for obj, pendente, pausada in rows]


@doses_previstas_router.get("/{id}", response_model=s.C5DoseResponse)
async def obter_dose(id: str, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("doses_previstas:ler"))):
    return await _dose_response(db, await _get(db, m.DosePrevista, id, context))


@administracoes_router.get("/", response_model=list[s.C5AdministracaoResponse])
async def listar_administracoes(residente_id: str | None = None, prescricao_id: str | None = None, dose_prevista_id: str | None = None,
    a_partir_de: AwareDatetime | None = None,
    skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("administracoes:ler"))):
    await _parents(db, context, residente_id, prescricao_id, dose_prevista_id)
    query = select(m.Administracao).where(m.Administracao.ilpi_id == context.ilpi_id)
    for key, value in (("residente_id", residente_id), ("prescricao_id", prescricao_id), ("dose_prevista_id", dose_prevista_id)):
        if value is not None:
            query = query.where(getattr(m.Administracao, key) == value)
    if a_partir_de is not None:
        query = query.where(m.Administracao.ocorrido_em >= _utc(a_partir_de))
    objects = (await db.scalars(query.order_by(
        m.Administracao.ocorrido_em.desc(), m.Administracao.id).offset(skip).limit(limit))).all()
    # #11 (D2): o que foi dado e por quem, para a tela de correcao conferir sem
    # novas consultas. Contexto do proprio registro (mesma ILPI), nao acesso novo.
    prescricao_ids = {obj.prescricao_id for obj in objects}
    medicamentos = dict((await db.execute(select(m.Prescricao.id, m.Medicamento.nome).join(
        m.Medicamento, (m.Medicamento.id == m.Prescricao.medicamento_id) & (m.Medicamento.ilpi_id == m.Prescricao.ilpi_id)).where(
        m.Prescricao.ilpi_id == context.ilpi_id, m.Prescricao.id.in_(prescricao_ids)))).all()) if prescricao_ids else {}
    # R5 (#489): tambem quem estornou, para a etiqueta "Anulada".
    usuario_ids = {obj.executor_id for obj in objects} | {obj.estornado_por for obj in objects if obj.estornado_por}
    nomes = dict((await db.execute(select(m.User.id, m.User.nome).where(m.User.id.in_(usuario_ids)))).all()) if usuario_ids else {}
    # E1.5 (#372): horario previsto e dose prescrita para conferir; "anulada" = estorno sem substituto.
    dose_ids = {obj.dose_prevista_id for obj in objects}
    dados_dose = {row[0]: row[1:] for row in (await db.execute(select(
        m.DosePrevista.id, m.DosePrevista.previsto_em, m.DosePrevista.origem, m.DosePrevista.motivo_sob_demanda).where(
        m.DosePrevista.ilpi_id == context.ilpi_id, m.DosePrevista.id.in_(dose_ids)))).all()} if dose_ids else {}
    previstos = {k: v[0] for k, v in dados_dose.items()}
    doses = {row[0]: (row[1], row[2]) for row in (await db.execute(select(m.Prescricao.id, m.Prescricao.dose, m.Prescricao.unidade).where(
        m.Prescricao.ilpi_id == context.ilpi_id, m.Prescricao.id.in_(prescricao_ids)))).all()} if prescricao_ids else {}
    estornados = [obj.id for obj in objects if obj.estornado_em is not None]
    substituidos = set((await db.scalars(select(m.Administracao.substitui_id).where(
        m.Administracao.ilpi_id == context.ilpi_id, m.Administracao.substitui_id.in_(estornados)))).all()) if estornados else set()
    return [{**_data(obj), "descricao": medicamentos.get(obj.prescricao_id), "executor_nome": nomes.get(obj.executor_id),
             "estornado_por_nome": nomes.get(obj.estornado_por),
             "previsto_em": _utc(previstos.get(obj.dose_prevista_id)),
             "dose_prescrita": doses.get(obj.prescricao_id, (None, None))[0],
             "unidade": doses.get(obj.prescricao_id, (None, None))[1],
             "anulada": obj.estornado_em is not None and obj.id not in substituidos,
             "origem": dados_dose.get(obj.dose_prevista_id, (None, None, None))[1],
             "motivo_sob_demanda": dados_dose.get(obj.dose_prevista_id, (None, None, None))[2]}
            for obj in objects]


@administracoes_router.get("/{id}", response_model=s.C5AdministracaoResponse)
async def obter_administracao(id: str, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("administracoes:ler"))):
    return _data(await _get(db, m.Administracao, id, context))


@administracoes_router.post("/", response_model=s.C5AdministracaoResponse, status_code=201)
async def registrar_administracao(payload: s.C5AdministracaoCreate, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("administracoes:criar"))):
    async with _write(db):
        dose = await _get(db, m.DosePrevista, payload.dose_prevista_id, context)
        obj = await _lock_prescricao(db, dose.prescricao_id, context)
        dose = await _get(db, m.DosePrevista, payload.dose_prevista_id, context)
        if dose.origem == "sob_demanda":
            _fail("Dose \"se necessário\" já registrada. Para corrigir, estorne o registro anterior.")
        now = _now_utc()
        await _validate_fact(db, obj, dose, payload, context, now)
        if not (await _dose_response(db, dose))["pendente"]:
            _fail("Esta dose já tem um registro. Para corrigir, estorne o registro anterior.")
        chaves, justificativa = await _divergencias_dose(db, obj, dose, payload, context)
        registro = await _record(db, dose, payload, context, request, now, divergencias=chaves,
                                 justificativa_divergencia=justificativa)
        result = _data(registro)
    return result


async def _divergencias_dose(db, prescricao, dose, payload, context):
    """E1.3 (#372): quantidade diferente da prescrita e registro fora da janela pedem justificativa."""
    if payload.resultado != "administrada":
        return None, None
    fuso = await fuso_da_ilpi(db, context.ilpi_id)
    antes, depois = await dv.janela(db, context.ilpi_id, "dose")
    itens = dv.de_quantidade(dv.quantidade_prescrita(prescricao.dose), payload.quantidade_realizada, prescricao.unidade)
    itens += dv.de_janela(_utc(dose.previsto_em), _utc(payload.ocorrido_em), antes, depois, fuso)
    return dv.exigir_justificativa(itens, payload.justificativa_divergencia)


async def _linhagem(db, prescricao, context) -> list[str]:
    """A prescricao e as versoes que ela substituiu (anterior_id): o intervalo e o
    maximo do SOS contam o que foi dado do mesmo tratamento, mesmo antes da troca."""
    ids, atual = [prescricao.id], prescricao.anterior_id
    while atual is not None and atual not in ids:
        ids.append(atual)
        atual = await db.scalar(select(m.Prescricao.anterior_id).where(
            m.Prescricao.id == atual, m.Prescricao.ilpi_id == context.ilpi_id))
    return ids


async def _divergencias_sos(db, prescricao, payload, context, ocorrido):
    """#435 (D11): no SOS, quantidade, intervalo minimo e maximo em 24 h pedem
    justificativa e nao bloqueiam. A janela (048) nao se aplica: nao ha horario."""
    if payload.resultado != "administrada":
        return None, None
    fuso = await fuso_da_ilpi(db, context.ilpi_id)
    itens = dv.de_quantidade(dv.quantidade_prescrita(prescricao.dose), payload.quantidade_realizada, prescricao.unidade)
    linhagem = await _linhagem(db, prescricao, context)
    dadas = select(m.Administracao.ocorrido_em).where(
        m.Administracao.ilpi_id == context.ilpi_id, m.Administracao.prescricao_id.in_(linhagem),
        m.Administracao.resultado == "administrada", m.Administracao.estornado_em.is_(None))
    intervalo = timedelta(minutes=prescricao.sos_intervalo_minimo_min)
    perto = [_utc(v) for v in (await db.scalars(dadas.where(
        m.Administracao.ocorrido_em > ocorrido - intervalo, m.Administracao.ocorrido_em < ocorrido + intervalo))).all()]
    if perto:
        mais_perto = min(perto, key=lambda v: abs(v - ocorrido))
        itens.append({"chave": "intervalo_minimo", "texto": (
            f"Outra dose registrada às {mais_perto.astimezone(fuso).strftime('%H:%M')}: intervalo menor que o "
            f"mínimo prescrito ({prescricao.sos_intervalo_minimo_min} min).")})
    em_24h = len((await db.scalars(dadas.where(
        m.Administracao.ocorrido_em > ocorrido - timedelta(hours=24), m.Administracao.ocorrido_em <= ocorrido))).all())
    if em_24h + 1 > prescricao.sos_max_doses_24h:
        itens.append({"chave": "maximo_24h", "texto": (
            f"Esta seria a dose {em_24h + 1} em 24 horas; o máximo prescrito é {prescricao.sos_max_doses_24h}.")})
    return dv.exigir_justificativa(itens, payload.justificativa_divergencia)


@administracoes_router.post("/sob-demanda", response_model=s.C5AdministracaoResponse, status_code=201)
async def registrar_sob_demanda(payload: s.C5AdministracaoSobDemandaCreate, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("administracoes:criar"))):
    """#435: a dose do SOS nasce com a administracao, na mesma transacao, sob o lock da prescricao."""
    async with _write(db):
        obj = await _lock_prescricao(db, payload.prescricao_id, context)
        if obj.tipo_posologia != "se_necessario":
            _fail("Esta prescrição não é \"se necessário\": registre pela dose do horário.")
        programacao = await _programacao(db, obj, context)
        if programacao is None:
            _fail("A prescrição ainda não foi ativada.")
        now = _now_utc()
        ocorrido = _utc(payload.ocorrido_em)
        dose = m.DosePrevista(ilpi_id=context.ilpi_id, residente_id=obj.residente_id, prescricao_id=obj.id,
                              programacao_id=programacao.id, previsto_em=ocorrido, situacao="prevista",
                              origem="sob_demanda", motivo_sob_demanda=payload.motivo)
        await _validate_fact(db, obj, dose, payload, context, now)
        if await db.scalar(select(m.DosePrevista.id).where(
                m.DosePrevista.ilpi_id == context.ilpi_id, m.DosePrevista.programacao_id == programacao.id,
                m.DosePrevista.previsto_em == ocorrido)):
            _fail("Já existe um registro deste medicamento neste mesmo horário.")
        chaves, justificativa = await _divergencias_sos(db, obj, payload, context, ocorrido)
        db.add(dose)
        await _audit(db, dose, context, request, "prever")
        registro = await _record(db, dose, payload, context, request, now, divergencias=chaves,
                                 justificativa_divergencia=justificativa)
        result = {**_data(registro), "previsto_em": ocorrido, "origem": dose.origem,
                  "motivo_sob_demanda": dose.motivo_sob_demanda}
    return result


@administracoes_router.post("/{id}/estornar", response_model=s.C5AdministracaoResponse)
async def estornar_administracao(id: str, payload: s.C5Estorno, request: Request, db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("administracoes:corrigir"))):
    async with _write(db):
        original = await _get(db, m.Administracao, id, context)
        obj = await _lock_prescricao(db, original.prescricao_id, context)
        original = await _get(db, m.Administracao, id, context)
        if original.estornado_em is not None:
            _fail("Este registro já foi estornado.")
        dose = await _get(db, m.DosePrevista, original.dose_prevista_id, context)
        now = _now_utc()
        if payload.substituto is not None:
            if dose.origem == "sob_demanda" and payload.substituto.resultado == "omitida":
                _fail("Dose \"se necessário\" é registrada como administrada ou recusada.", 422)
            await _validate_fact(db, obj, dose, payload.substituto, context, now, historical=True)
        before = _data(original)
        original.estornado_em, original.estornado_por, original.motivo_estorno = now, context.user.id, payload.motivo
        # Flush the reversal before the replacement to release the partial unique index.
        await _audit(db, original, context, request, "estornar", before)
        result = _data(original)
        if payload.substituto is not None:
            result["substituto"] = _data(await _record(db, dose, payload.substituto, context, request, now, original.id))
        elif obj.situacao != "ativa" or dose.origem == "sob_demanda":
            # An isolated reversal must not resurrect an unexecutable dose.
            # #435: a dose do SOS so existe pelo registro; sem ele, nao vira pendente.
            before = _data(dose)
            dose.situacao, dose.cancelado_em, dose.cancelado_por = "cancelada", now, context.user.id
            dose.motivo_cancelamento = payload.motivo
            await _audit(db, dose, context, request, "cancelar", before)
    return result
