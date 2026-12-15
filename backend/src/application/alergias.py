"""#344 (Sprint 1, PR A): alergias estruturadas do residente.

Fonte oficial da alergia (D1). O texto ``residentes.alergias`` e legado, so
leitura (D6). Nada e editado nem apagado: corrigir = inativar com motivo e
registrar de novo. ``nenhuma_conhecida`` registra "nega alergias conhecidas"
(diferente de "nao informado", que e a ausencia de registro ativo).

Tenant e autor vem da sessao; residente de outra ILPI responde o mesmo 404 de
inexistente. A checagem contra a prescricao e da Issue B (#345) e usa
``normalizar_substancia``.
"""

import unicodedata
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from . import schemas as s
from .audit import add_audit
from .security import RESOURCE_NOT_FOUND, SecurityContext, require_ilpi_context, require_permission


router = APIRouter(prefix="/alergias", tags=["alergias"], dependencies=[Depends(require_ilpi_context)])

NENHUMA = "nenhuma_conhecida"


def normalizar_substancia(texto: str | None) -> str:
    """Minusculas, sem acento e com espacos simples: ``" Dipirona  Sódica"`` -> ``"dipirona sodica"``."""
    if not texto:
        return ""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


def _conflito(message: str):
    raise HTTPException(status_code=409, detail={"code": "ALERGIA_CONFLITO", "message": message})


def _missing():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso nao encontrado"})


def _dados(obj: m.AlergiaResidente, autor_nome: str | None = None) -> dict:
    data = {column.key: getattr(obj, column.key) for column in obj.__table__.columns}
    data["ativa"] = obj.inativada_em is None
    if autor_nome is not None:  # so na resposta; a auditoria segue igual
        data["autor_nome"] = autor_nome
    return data


async def _nomes(db: AsyncSession, objs) -> dict[str, str]:
    """E1.7 (#374): nome de quem registrou cada alergia (uma consulta)."""
    ids = {o.autor_id for o in objs if o.autor_id}
    if not ids:
        return {}
    return dict((await db.execute(select(m.User.id, m.User.nome).where(m.User.id.in_(ids)))).all())


async def _residente(db: AsyncSession, residente_id: str, context: SecurityContext, travar: bool = False) -> m.Residente:
    query = select(m.Residente).where(m.Residente.id == residente_id, m.Residente.instituicao_id == context.ilpi_id)
    if travar:
        # Serializa registros concorrentes do mesmo residente (PostgreSQL); no SQLite a escrita ja e serial.
        query = query.with_for_update()
    residente = await db.scalar(query)
    if residente is None:
        _missing()
    return residente


async def _ativas(db: AsyncSession, residente_id: str, context: SecurityContext) -> list[m.AlergiaResidente]:
    return list((await db.scalars(select(m.AlergiaResidente).where(
        m.AlergiaResidente.residente_id == residente_id,
        m.AlergiaResidente.ilpi_id == context.ilpi_id,
        m.AlergiaResidente.inativada_em.is_(None),
    ))).all())


@router.get("/", response_model=list[s.AlergiaResponse])
async def listar_alergias(
    residente_id: str | None = None,
    incluir_inativas: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("alergias:ler")),
):
    query = select(m.AlergiaResidente).where(m.AlergiaResidente.ilpi_id == context.ilpi_id)
    if residente_id is not None:
        await _residente(db, residente_id, context)
        query = query.where(m.AlergiaResidente.residente_id == residente_id)
    if not incluir_inativas:
        query = query.where(m.AlergiaResidente.inativada_em.is_(None))
    query = query.order_by(m.AlergiaResidente.created_at.desc(), m.AlergiaResidente.id).offset(skip).limit(limit)
    objs = (await db.scalars(query)).all()
    nomes = await _nomes(db, objs)
    return [_dados(obj, nomes.get(obj.autor_id)) for obj in objs]


@router.post("/", response_model=s.AlergiaResponse, status_code=201)
async def registrar_alergia(
    payload: s.AlergiaCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("alergias:registrar")),
):
    try:
        await _residente(db, payload.residente_id, context, travar=True)
        ativas = await _ativas(db, payload.residente_id, context)
        if payload.tipo == NENHUMA:
            if any(a.tipo == NENHUMA for a in ativas):
                _conflito("'Nega alergias conhecidas' já está registrado para este residente")
            if ativas:
                _conflito("Há alergia ativa registrada; inative-a com motivo antes de registrar 'nega alergias conhecidas'")
        else:
            if any(a.tipo == NENHUMA for a in ativas):
                _conflito("Este residente está com 'nega alergias conhecidas'; inative esse registro com motivo antes")
            chave = normalizar_substancia(payload.substancia)
            if any(normalizar_substancia(a.substancia) == chave for a in ativas):
                _conflito("Esta alergia já está registrada e ativa para este residente")
        obj = m.AlergiaResidente(**payload.model_dump(), ilpi_id=context.ilpi_id, autor_id=context.user.id)
        db.add(obj)
        await db.flush()
        await db.refresh(obj)
        add_audit(db, acao="alergias.registrar", entidade=obj.__tablename__, registro_id=obj.id,
                  usuario_id=context.user.id, ilpi_id=context.ilpi_id,
                  valores_posteriores=_dados(obj), request=request)
        result = _dados(obj, (await _nomes(db, [obj])).get(obj.autor_id))
        await db.commit()
    except IntegrityError:
        # Unico parcial de 'nenhuma_conhecida' ativo: corrida entre dois registros.
        await db.rollback()
        _conflito("Registro concorrente; recarregue as alergias do residente")
    except Exception:
        await db.rollback()
        raise
    return result


@router.post("/{id}/inativar", response_model=s.AlergiaResponse)
async def inativar_alergia(
    id: str,
    payload: s.AlergiaInativacao,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("alergias:inativar")),
):
    try:
        obj = await db.scalar(select(m.AlergiaResidente).where(
            m.AlergiaResidente.id == id, m.AlergiaResidente.ilpi_id == context.ilpi_id).with_for_update())
        if obj is None:
            _missing()
        if obj.inativada_em is not None:
            _conflito("Alergia já inativada")
        antes = _dados(obj)
        obj.inativada_em, obj.inativada_por, obj.motivo_inativacao = datetime.now(timezone.utc), context.user.id, payload.motivo
        await db.flush()
        add_audit(db, acao="alergias.inativar", entidade=obj.__tablename__, registro_id=obj.id,
                  usuario_id=context.user.id, ilpi_id=context.ilpi_id,
                  valores_anteriores=antes, valores_posteriores=_dados(obj), request=request)
        result = _dados(obj, (await _nomes(db, [obj])).get(obj.autor_id))
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return result
