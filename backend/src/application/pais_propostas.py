"""Pós-QA E5.2 (P24): proposta multidisciplinar de meta ou intervenção no PAIS.

Fisioterapia, Nutrição, Psicologia e Serviço Social propõem
(``planos_cuidados:propor``); a proposta não muda o plano. A RT
(``planos_cuidados:aprovar``) aceita, e a proposta vira meta ou intervenção do
PAIS em elaboração do residente, ou recusa com motivo. O plano vigente continua
imutável (só muda por nova versão), então aceitar exige um PAIS em rascunho ou
em elaboração.

Tenant e autoria vêm da sessão. Residente ou proposta de outra ILPI devolvem o
mesmo 404 de inexistente. Nada aqui gera programação ou cuidado no plantão.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from . import pais
from .schemas import FrequenciaPais, PerfilResponsavelPais
from .security import RESOURCE_NOT_FOUND, SecurityContext, require_ilpi_context, require_permission

router = APIRouter(prefix="/pais-propostas", tags=["pais-propostas"], dependencies=[Depends(require_ilpi_context)])

LER, PROPOR, DECIDIR = "planos_cuidados:ler", "planos_cuidados:propor", "planos_cuidados:aprovar"
SEM_PAIS_EM_ELABORACAO = "SEM_PAIS_EM_ELABORACAO"


def _nao_encontrado():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})


class PropostaNova(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    residente_id: str
    tipo: Literal["meta", "intervencao"]
    descricao: Annotated[str, Field(min_length=1)]
    justificativa: Optional[str] = None
    # Meta
    indicador: Optional[Annotated[str, Field(max_length=255)]] = None
    valor_esperado: Optional[Annotated[str, Field(max_length=255)]] = None
    prazo: Optional[date] = None
    # Intervenção
    frequencia: FrequenciaPais = None
    horario: Optional[Annotated[str, Field(max_length=20)]] = None
    perfil_responsavel: PerfilResponsavelPais = None
    instrucoes: Optional[str] = None

    @model_validator(mode="after")
    def campos_do_tipo(self):
        if self.tipo == "meta" and any((self.frequencia, self.horario, self.perfil_responsavel, self.instrucoes)):
            raise ValueError("Frequência, horário, área e instruções são da intervenção, não da meta")
        if self.tipo == "intervencao" and any((self.indicador, self.valor_esperado, self.prazo)):
            raise ValueError("Indicador, valor esperado e prazo são da meta, não da intervenção")
        return self


class Recusa(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    motivo: Annotated[str, Field(min_length=1, max_length=500)]


class PropostaSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    residente_id: str
    tipo: str
    descricao: str
    justificativa: Optional[str] = None
    indicador: Optional[str] = None
    valor_esperado: Optional[str] = None
    prazo: Optional[date] = None
    frequencia: Optional[str] = None
    horario: Optional[str] = None
    perfil_responsavel: Optional[str] = None
    instrucoes: Optional[str] = None
    autor_nome: str
    autor_perfil: Optional[str] = None
    created_at: datetime
    situacao: str
    decidido_por_nome: Optional[str] = None
    decidido_em: Optional[datetime] = None
    motivo_decisao: Optional[str] = None
    plano_destino_id: Optional[str] = None
    item_id: Optional[str] = None


async def _residente(db: AsyncSession, context: SecurityContext, residente_id: str) -> None:
    achou = await db.scalar(select(m.Residente.id).where(
        m.Residente.id == residente_id, m.Residente.instituicao_id == context.ilpi_id))
    if achou is None:
        _nao_encontrado()


async def _proposta(db: AsyncSession, context: SecurityContext, proposta_id: str) -> m.PaisProposta:
    """Trava a proposta pendente (primeiro DML da decisão): duas decisões ao mesmo tempo não passam."""
    da_ilpi = (m.PaisProposta.id == proposta_id, m.PaisProposta.ilpi_id == context.ilpi_id)
    with db.no_autoflush:
        travou = await db.execute(update(m.PaisProposta).where(*da_ilpi, m.PaisProposta.situacao == "pendente")
                                  .values(situacao="pendente").execution_options(synchronize_session=False))
    if travou.rowcount != 1:
        if await db.scalar(select(m.PaisProposta.id).where(*da_ilpi)) is None:
            _nao_encontrado()
        pais._fail("Esta proposta já foi decidida")
    return await db.scalar(select(m.PaisProposta).where(*da_ilpi).execution_options(populate_existing=True))


@router.get("/", response_model=list[PropostaSaida])
async def listar(residente_id: str, situacao: Optional[Literal["pendente", "aceita", "recusada"]] = None,
                 db: AsyncSession = Depends(get_db), context: SecurityContext = Depends(require_permission(LER))):
    await _residente(db, context, residente_id)
    q = select(m.PaisProposta).where(m.PaisProposta.ilpi_id == context.ilpi_id,
                                     m.PaisProposta.residente_id == residente_id)
    if situacao:
        q = q.where(m.PaisProposta.situacao == situacao)
    return (await db.scalars(q.order_by(m.PaisProposta.created_at.desc(), m.PaisProposta.id).limit(200))).all()


@router.post("/", response_model=PropostaSaida, status_code=201)
async def propor(payload: PropostaNova, request: Request, db: AsyncSession = Depends(get_db),
                 context: SecurityContext = Depends(require_permission(PROPOR))):
    async with pais._write(db):
        await _residente(db, context, payload.residente_id)
        obj = m.PaisProposta(**payload.model_dump(), ilpi_id=context.ilpi_id, situacao="pendente",
                             autor_id=context.user.id, autor_nome=context.user.nome,
                             autor_perfil=context.perfil.nome)
        db.add(obj)
        await pais._audit(db, obj, context, request, "propor")
    await db.refresh(obj)
    return obj


async def _plano_em_elaboracao(db: AsyncSession, context: SecurityContext, residente_id: str):
    plano_id = await db.scalar(select(m.PlanoCuidados.id).where(
        m.PlanoCuidados.ilpi_id == context.ilpi_id, m.PlanoCuidados.residente_id == residente_id,
        m.PlanoCuidados.situacao.in_(pais.DRAFT_STATES),
    ).order_by(m.PlanoCuidados.created_at.desc(), m.PlanoCuidados.id).limit(1))
    if plano_id is None:
        raise HTTPException(status_code=409, detail={"code": SEM_PAIS_EM_ELABORACAO, "message": (
            "Não há PAIS em elaboração para este residente. O plano vigente não muda sozinho: "
            "crie uma nova versão e aceite a proposta nela.")})
    # Mesmo lock das transições do PAIS: aceitar concorre com revisar e aprovar.
    plano = await pais._lock_plano(db, plano_id, context)
    await pais._require_draft(plano)
    return plano


@router.post("/{proposta_id}/aceitar", response_model=PropostaSaida)
async def aceitar(proposta_id: str, request: Request, db: AsyncSession = Depends(get_db),
                  context: SecurityContext = Depends(require_permission(DECIDIR))):
    async with pais._write(db):
        obj = await _proposta(db, context, proposta_id)
        plano = await _plano_em_elaboracao(db, context, obj.residente_id)
        if obj.tipo == "meta":
            item = m.PaisMeta(ilpi_id=context.ilpi_id, plano_id=plano.id, situacao="ativa", descricao=obj.descricao,
                              indicador=obj.indicador, valor_esperado=obj.valor_esperado, prazo=obj.prazo)
        else:
            item = m.PaisIntervencao(ilpi_id=context.ilpi_id, plano_id=plano.id, situacao="ativa",
                                     descricao=obj.descricao, frequencia=obj.frequencia, horario=obj.horario,
                                     perfil_responsavel=obj.perfil_responsavel, instrucoes=obj.instrucoes)
        db.add(item)
        await pais._audit(db, item, context, request, "criar")
        before = pais._data(obj)
        obj.situacao, obj.plano_destino_id, obj.item_id = "aceita", plano.id, item.id
        obj.decidido_por, obj.decidido_por_nome, obj.decidido_em = context.user.id, context.user.nome, datetime.now(timezone.utc)
        await pais._audit(db, obj, context, request, "aceitar", before)
    await db.refresh(obj)
    return obj


@router.post("/{proposta_id}/recusar", response_model=PropostaSaida)
async def recusar(proposta_id: str, payload: Recusa, request: Request, db: AsyncSession = Depends(get_db),
                  context: SecurityContext = Depends(require_permission(DECIDIR))):
    async with pais._write(db):
        obj = await _proposta(db, context, proposta_id)
        before = pais._data(obj)
        obj.situacao, obj.motivo_decisao = "recusada", payload.motivo
        obj.decidido_por, obj.decidido_por_nome, obj.decidido_em = context.user.id, context.user.nome, datetime.now(timezone.utc)
        await pais._audit(db, obj, context, request, "recusar", before)
    await db.refresh(obj)
    return obj
