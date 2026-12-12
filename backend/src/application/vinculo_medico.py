"""#383 (pós-QA E2.2, P15): vínculo entre médico e residente.

O perfil Médico só abre a ficha/prontuário e só prescreve para a residente que
acompanha (vínculo ativo em ``residente_medicos``). Os demais perfis não mudam.
Vínculo simples (P15): sem exceção de urgência ou plantonista; a lista de
residentes e a Emergência não passam por aqui.

Cadastro: quem atualiza residentes (``residentes:atualizar``) vincula e encerra;
quem lê residentes vê o vínculo. Tudo auditado. Encerrar não apaga.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .audit import add_audit
from .security import (RESOURCE_NOT_FOUND, SecurityContext, registrar_negativa, require_ilpi_context,
                       require_permission)

PERFIL_MEDICO = "medico"
SEM_VINCULO = "SEM_VINCULO_MEDICO"

vinculos_medicos_router = APIRouter(prefix="/vinculos-medicos", tags=["vinculos-medicos"],
                                    dependencies=[Depends(require_ilpi_context)])


def exige_vinculo(context: SecurityContext) -> bool:
    return context.perfil.chave == PERFIL_MEDICO


async def _funcionario_da_sessao(db, context) -> m.Funcionario | None:
    return (await db.execute(select(m.Funcionario).where(
        m.Funcionario.usuario_id == context.user.id, m.Funcionario.ilpi_id == context.ilpi_id,
        m.Funcionario.situacao == "ativo"))).scalars().first()


async def tem_vinculo(db: AsyncSession, context: SecurityContext, residente_id: str) -> bool:
    func = await _funcionario_da_sessao(db, context)
    if func is None:
        return False
    return (await db.execute(select(m.ResidenteMedico.id).where(
        m.ResidenteMedico.ilpi_id == context.ilpi_id, m.ResidenteMedico.residente_id == residente_id,
        m.ResidenteMedico.funcionario_id == func.id, m.ResidenteMedico.situacao == "ativo"))).first() is not None


async def exigir_vinculo_medico(db: AsyncSession, context: SecurityContext, residente_id: str,
                                request: Request | None = None) -> None:
    """403 para o perfil Médico sem vínculo ativo com a residente (negativa na auditoria)."""
    if not exige_vinculo(context) or await tem_vinculo(db, context, residente_id):
        return
    await registrar_negativa(db, context, "vinculo_medico", request, residente_id)
    raise HTTPException(status_code=403, detail={
        "code": SEM_VINCULO, "message": "Você não acompanha esta residente. Peça o vínculo à coordenação."})


class VinculoNovo(BaseModel):
    residente_id: str = Field(min_length=1, max_length=36)
    funcionario_id: str = Field(min_length=1, max_length=36)


class VinculoSaida(BaseModel):
    id: str
    residente_id: str
    funcionario_id: str
    medico_nome: str | None = None
    situacao: str
    criado_em: datetime | None = None
    encerrado_em: datetime | None = None


class MedicoDisponivel(BaseModel):
    funcionario_id: str
    nome: str


def _nao_encontrado():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})


async def _medicos_da_ilpi(db, ilpi_id) -> dict[str, str]:
    """Funcionários ativos cujo usuário tem vínculo ativo com o perfil Médico nesta ILPI."""
    linhas = (await db.execute(
        select(m.Funcionario.id, m.Funcionario.nome)
        .join(m.UsuarioIlpiPerfil, m.UsuarioIlpiPerfil.usuario_id == m.Funcionario.usuario_id)
        .join(m.Perfil, m.Perfil.id == m.UsuarioIlpiPerfil.perfil_id)
        .where(m.Funcionario.ilpi_id == ilpi_id, m.Funcionario.situacao == "ativo",
               m.UsuarioIlpiPerfil.ilpi_id == ilpi_id, m.UsuarioIlpiPerfil.situacao == "ativo",
               m.Perfil.chave == PERFIL_MEDICO))).all()
    return dict(linhas)


async def _saida(db, ilpi_id, vinculos) -> list[dict]:
    ids = {v.funcionario_id for v in vinculos}
    nomes = dict((await db.execute(select(m.Funcionario.id, m.Funcionario.nome).where(
        m.Funcionario.id.in_(ids), m.Funcionario.ilpi_id == ilpi_id))).all()) if ids else {}
    return [{"id": v.id, "residente_id": v.residente_id, "funcionario_id": v.funcionario_id,
             "medico_nome": nomes.get(v.funcionario_id), "situacao": v.situacao,
             "criado_em": v.criado_em, "encerrado_em": v.encerrado_em} for v in vinculos]


async def _residente(db, context, residente_id) -> m.Residente:
    obj = (await db.execute(select(m.Residente).where(
        m.Residente.id == residente_id, m.Residente.instituicao_id == context.ilpi_id))).scalar_one_or_none()
    if obj is None:
        _nao_encontrado()
    return obj


@vinculos_medicos_router.get("/medicos", response_model=list[MedicoDisponivel])
async def listar_medicos(db: AsyncSession = Depends(get_db),
                         context: SecurityContext = Depends(require_permission("residentes:atualizar"))):
    medicos = await _medicos_da_ilpi(db, context.ilpi_id)
    return [{"funcionario_id": k, "nome": v} for k, v in sorted(medicos.items(), key=lambda kv: kv[1])]


@vinculos_medicos_router.get("/", response_model=list[VinculoSaida])
async def listar_vinculos(residente_id: str = Query(..., min_length=1, max_length=36),
                          incluir_encerrados: bool = False, db: AsyncSession = Depends(get_db),
                          context: SecurityContext = Depends(require_permission("residentes:ler"))):
    await _residente(db, context, residente_id)
    consulta = select(m.ResidenteMedico).where(m.ResidenteMedico.ilpi_id == context.ilpi_id,
                                               m.ResidenteMedico.residente_id == residente_id)
    if not incluir_encerrados:
        consulta = consulta.where(m.ResidenteMedico.situacao == "ativo")
    vinculos = (await db.scalars(consulta.order_by(m.ResidenteMedico.criado_em))).all()
    return await _saida(db, context.ilpi_id, vinculos)


@vinculos_medicos_router.post("/", response_model=VinculoSaida, status_code=201)
async def vincular(payload: VinculoNovo, request: Request, db: AsyncSession = Depends(get_db),
                   context: SecurityContext = Depends(require_permission("residentes:atualizar"))):
    await _residente(db, context, payload.residente_id)
    medicos = await _medicos_da_ilpi(db, context.ilpi_id)
    if payload.funcionario_id not in medicos:
        raise HTTPException(status_code=422, detail={
            "code": "NAO_E_MEDICO", "message": "Escolha um funcionário ativo com o perfil Médico nesta ILPI."})
    existente = (await db.execute(select(m.ResidenteMedico).where(
        m.ResidenteMedico.ilpi_id == context.ilpi_id, m.ResidenteMedico.residente_id == payload.residente_id,
        m.ResidenteMedico.funcionario_id == payload.funcionario_id,
        m.ResidenteMedico.situacao == "ativo"))).scalar_one_or_none()
    if existente is not None:
        raise HTTPException(status_code=409, detail={
            "code": "VINCULO_EXISTENTE", "message": "Este médico já acompanha a residente."})
    obj = m.ResidenteMedico(ilpi_id=context.ilpi_id, residente_id=payload.residente_id,
                            funcionario_id=payload.funcionario_id, situacao="ativo", criado_por=context.user.id,
                            criado_em=datetime.now(timezone.utc))
    db.add(obj)
    await db.flush()
    add_audit(db, acao="vinculo_medico.criar", entidade="residente_medicos", registro_id=obj.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id, request=request,
              valores_posteriores={"residente_id": obj.residente_id, "medico": medicos[obj.funcionario_id],
                                   "funcionario_id": obj.funcionario_id})
    await db.commit()
    return (await _saida(db, context.ilpi_id, [obj]))[0]


@vinculos_medicos_router.post("/{vinculo_id}/encerrar", response_model=VinculoSaida)
async def encerrar(vinculo_id: str, request: Request, db: AsyncSession = Depends(get_db),
                   context: SecurityContext = Depends(require_permission("residentes:atualizar"))):
    obj = (await db.execute(select(m.ResidenteMedico).where(
        m.ResidenteMedico.id == vinculo_id, m.ResidenteMedico.ilpi_id == context.ilpi_id))).scalar_one_or_none()
    if obj is None:
        _nao_encontrado()
    if obj.situacao != "ativo":
        raise HTTPException(status_code=409, detail={"code": "VINCULO_ENCERRADO", "message": "Vínculo já encerrado."})
    obj.situacao, obj.encerrado_por, obj.encerrado_em = "encerrado", context.user.id, datetime.now(timezone.utc)
    add_audit(db, acao="vinculo_medico.encerrar", entidade="residente_medicos", registro_id=obj.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id, request=request,
              valores_anteriores={"situacao": "ativo"},
              valores_posteriores={"situacao": "encerrado", "residente_id": obj.residente_id,
                                   "funcionario_id": obj.funcionario_id})
    await db.commit()
    return (await _saida(db, context.ilpi_id, [obj]))[0]
