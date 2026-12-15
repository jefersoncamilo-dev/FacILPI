"""Consulta da trilha de auditoria (complementar D5): so leitura, so a ILPI da sessao.

A trilha pode conter dados assistenciais; por isso o escopo global nao consulta
aqui, mesmo com ``auditoria:ler`` (Platform nao tem acesso clinico implicito).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .auditoria_legivel import _json, acoes_que_casam, detalhes, resolver_nomes, rotulo_acao
from .security import (ILPI_SCOPE, SecurityContext, allowed_permission_keys, get_security_context,
                       registrar_negativa, require_permission)

auditoria_router = APIRouter(prefix="/auditoria", tags=["auditoria"])


class DetalheAuditoria(BaseModel):
    campo: str
    rotulo: str
    antes: Optional[Any] = None
    depois: Optional[Any] = None


class AuditoriaItem(BaseModel):
    id: str
    acao: str
    # #387 (E2.7): nome legivel da acao e detalhes com nomes no lugar de IDs.
    acao_rotulo: str = ""
    entidade: Optional[str] = None
    registro_id: Optional[str] = None
    usuario_id: Optional[str] = None
    usuario_nome: Optional[str] = None
    valores_anteriores: Optional[str] = None
    valores_posteriores: Optional[str] = None
    detalhes: list[DetalheAuditoria] = []
    created_at: datetime


class PessoaAuditoria(BaseModel):
    id: str
    nome: str


def _exigir_ilpi(context: SecurityContext) -> None:
    if context.scope != ILPI_SCOPE or not context.ilpi_id:
        raise HTTPException(status_code=403, detail={"code": "ILPI_CONTEXT_REQUIRED", "message": "Selecione uma instituição."})


# E2.8 (#389): telas que o frontend bloqueia na entrada, com a permissao que exigem.
TELAS_PROTEGIDAS = {"/medicacao": "prescricoes:ler", "/pia": "pia:ler"}


class NegativaDeTela(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tela: Literal["/medicacao", "/pia"]


@auditoria_router.post("/negativa", status_code=204)
async def registrar_negativa_de_tela(payload: NegativaDeTela, request: Request, db: AsyncSession = Depends(get_db),
                                     context: SecurityContext = Depends(get_security_context)):
    """#389 (E2.8): a tela negada na entrada fica na auditoria (usuario e perfil da sessao).

    So registra se a sessao de fato nao tem a permissao da tela: ninguem forja
    negativa para quem pode. Nao exige ``auditoria:ler``: quem e negado nao le a trilha.
    """
    _exigir_ilpi(context)
    permissao = TELAS_PROTEGIDAS[payload.tela]
    if permissao in await allowed_permission_keys(db, context):
        return Response(status_code=204)
    await registrar_negativa(db, context, permissao, request, tela=payload.tela)
    return Response(status_code=204)


@auditoria_router.get("/pessoas", response_model=list[PessoaAuditoria])
async def pessoas_da_auditoria(db: AsyncSession = Depends(get_db),
                               context: SecurityContext = Depends(require_permission("auditoria:ler"))):
    """#387: quem aparece na trilha desta ILPI, para o filtro por pessoa."""
    _exigir_ilpi(context)
    linhas = (await db.execute(select(m.User.id, m.User.nome).join(m.Auditoria, m.Auditoria.usuario_id == m.User.id)
                               .where(m.Auditoria.ilpi_id == context.ilpi_id).distinct())).all()
    return sorted(({"id": i, "nome": n} for i, n in linhas), key=lambda p: p["nome"])


@auditoria_router.get("/", response_model=list[AuditoriaItem])
async def listar_auditoria(
    acao: Optional[str] = Query(None, max_length=100),
    entidade: Optional[str] = Query(None, max_length=100),
    usuario_id: Optional[str] = Query(None, max_length=36),
    texto: Optional[str] = Query(None, max_length=100),
    residente_id: Optional[str] = Query(None, max_length=36),
    residente: Optional[str] = Query(None, max_length=100),
    de: Optional[datetime] = None,
    ate: Optional[datetime] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("auditoria:ler")),
):
    _exigir_ilpi(context)
    q = (
        select(m.Auditoria, m.User.nome)
        .outerjoin(m.User, m.User.id == m.Auditoria.usuario_id)
        .where(m.Auditoria.ilpi_id == context.ilpi_id)
    )
    if acao:
        q = q.where(m.Auditoria.acao == acao)
    if entidade:
        q = q.where(m.Auditoria.entidade == entidade)
    if usuario_id:
        q = q.where(m.Auditoria.usuario_id == usuario_id)
    if texto and texto.strip():
        # #387: texto parcial no codigo ou no nome legivel da acao ("estornar" e "estorno" acham os estornos).
        acoes = (await db.execute(select(m.Auditoria.acao).where(m.Auditoria.ilpi_id == context.ilpi_id).distinct())).scalars()
        casam = acoes_que_casam(texto, acoes)
        alvo = f"%{texto.strip().lower()}%"
        q = q.where(or_(m.Auditoria.acao.in_(casam) if casam else False,
                        func.lower(m.Auditoria.entidade).like(alvo)))
    residentes = [residente_id] if residente_id else []
    if residente and residente.strip():
        residentes += (await db.execute(select(m.Residente.id).where(
            m.Residente.instituicao_id == context.ilpi_id,
            func.lower(m.Residente.nome).like(f"%{residente.strip().lower()}%")).limit(50))).scalars().all()
        if not residentes:
            return []
    if residentes:
        q = q.where(or_(*[cond for rid in residentes for cond in (
            m.Auditoria.registro_id == rid,
            m.Auditoria.valores_posteriores.contains(rid),
            m.Auditoria.valores_anteriores.contains(rid))]))
    if de:
        q = q.where(m.Auditoria.created_at >= de)
    if ate:
        q = q.where(m.Auditoria.created_at <= ate)
    linhas = (await db.execute(
        q.order_by(m.Auditoria.created_at.desc(), m.Auditoria.id.desc()).offset(skip).limit(limit)
    )).all()
    pares = [(_json(a.valores_anteriores), _json(a.valores_posteriores)) for a, _ in linhas]
    nomes = await resolver_nomes(db, context.ilpi_id, pares)
    return [
        AuditoriaItem(
            id=a.id, acao=a.acao, acao_rotulo=rotulo_acao(a.acao), entidade=a.entidade, registro_id=a.registro_id,
            usuario_id=a.usuario_id, usuario_nome=nome, valores_anteriores=a.valores_anteriores,
            valores_posteriores=a.valores_posteriores, detalhes=detalhes(antes, depois, nomes),
            created_at=a.created_at,
        )
        for (a, nome), (antes, depois) in zip(linhas, pares)
    ]
