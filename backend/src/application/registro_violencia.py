"""Pós-QA E4.5 (P23): registro restrito de violência ou negligência.

Separado da anamnese. Acesso só Serviço Social, Psicologia e RT
(``registro_violencia:ler`` e ``registro_violencia:registrar``). A restrição
é da matriz (``security.PERFIS_DO_REGISTRO_RESTRITO``): nenhum outro perfil
exerce as chaves, nem o Gestor (P23, padrão "não vê"), nem perfil
personalizado, mesmo que o banco as conceda.

Cada leitura gera auditoria (``registro_violencia.lido``). A trilha guarda
quem leu, quando e de qual residente, nunca o conteúdo: a auditoria é lida
pelo Gestor. Registro não se apaga nem se edita: correção é estorno com motivo,
feito por quem registrou ou pela RT (revalidação 16/12, menor privilégio).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .audit import add_audit
from .security import (
    RESOURCE_NOT_FOUND, SecurityContext, pode_estornar_registro_restrito, registrar_negativa, require_ilpi_context,
    require_permission,
)

router = APIRouter(prefix="/residentes", tags=["registro-violencia"], dependencies=[Depends(require_ilpi_context)])

LER, REGISTRAR = "registro_violencia:ler", "registro_violencia:registrar"
TIPOS = ("fisica", "psicologica", "financeira", "institucional", "outra")


def _nao_encontrado():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})


class RegistroNovo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo: Literal["fisica", "psicologica", "financeira", "institucional", "outra"]
    tipo_outro: Optional[str] = Field(None, max_length=120)
    ocorrido_em: Optional[date] = None
    houve_denuncia: bool = False
    denuncia_detalhe: Optional[str] = Field(None, max_length=500)
    observacao: str = Field(min_length=1, max_length=4000)

    @field_validator("tipo_outro", "denuncia_detalhe", "observacao", mode="before")
    @classmethod
    def _vazio(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v

    @field_validator("ocorrido_em")
    @classmethod
    def _passada(cls, v):
        if v is not None and v > date.today():
            raise ValueError("A data não pode ser futura")
        return v

    @model_validator(mode="after")
    def _coerente(self):
        if self.tipo == "outra" and not self.tipo_outro:
            raise ValueError("Descreva o tipo")
        if self.tipo != "outra":
            self.tipo_outro = None
        if not self.houve_denuncia:
            self.denuncia_detalhe = None
        return self


class Estorno(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivo: str = Field(min_length=3, max_length=500)


class RegistroSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    residente_id: str
    tipo: str
    tipo_outro: Optional[str] = None
    ocorrido_em: Optional[date] = None
    houve_denuncia: bool
    denuncia_detalhe: Optional[str] = None
    observacao: str
    autor_nome: str
    created_at: datetime
    estornado_em: Optional[datetime] = None
    motivo_estorno: Optional[str] = None
    # Calculado pela sessão (autor ou RT); a tela só esconde o botão.
    pode_estornar: bool = False


def _saida(obj, context) -> RegistroSaida:
    return RegistroSaida.model_validate(obj).model_copy(update={
        "pode_estornar": obj.estornado_em is None and pode_estornar_registro_restrito(context, obj.autor_id)})


async def _residente(db, residente_id, context):
    if await db.scalar(select(m.Residente.id).where(m.Residente.id == residente_id,
                                                    m.Residente.instituicao_id == context.ilpi_id)) is None:
        _nao_encontrado()


def _auditar(db, request, context, acao, registro_id, residente_id):
    # Sem conteúdo: só o ato, o residente e quem fez (a auditoria é lida pelo Gestor).
    add_audit(db, acao=acao, entidade="registros_violencia", registro_id=registro_id, usuario_id=context.user.id,
              ilpi_id=context.ilpi_id, valores_posteriores={"residente_id": residente_id}, request=request)


@router.get("/{residente_id}/registro-violencia", response_model=list[RegistroSaida])
async def listar(residente_id: str, request: Request, db: AsyncSession = Depends(get_db),
                 context: SecurityContext = Depends(require_permission(LER))):
    await _residente(db, residente_id, context)
    itens = (await db.scalars(select(m.RegistroViolencia).where(
        m.RegistroViolencia.ilpi_id == context.ilpi_id, m.RegistroViolencia.residente_id == residente_id,
    ).order_by(m.RegistroViolencia.created_at.desc(), m.RegistroViolencia.id))).all()
    # Toda leitura deixa trilha, mesmo quando não há registro.
    _auditar(db, request, context, "registro_violencia.lido", residente_id, residente_id)
    await db.commit()
    return [_saida(i, context) for i in itens]


@router.post("/{residente_id}/registro-violencia", response_model=RegistroSaida, status_code=201)
async def registrar(residente_id: str, payload: RegistroNovo, request: Request, db: AsyncSession = Depends(get_db),
                    context: SecurityContext = Depends(require_permission(REGISTRAR))):
    await _residente(db, residente_id, context)
    obj = m.RegistroViolencia(**payload.model_dump(), residente_id=residente_id, ilpi_id=context.ilpi_id,
                              autor_id=context.user.id, autor_nome=context.user.nome)
    db.add(obj)
    await db.flush()
    _auditar(db, request, context, "registro_violencia.registrado", obj.id, residente_id)
    await db.commit()
    await db.refresh(obj)
    return _saida(obj, context)


@router.post("/{residente_id}/registro-violencia/{registro_id}/estornar", response_model=RegistroSaida)
async def estornar(residente_id: str, registro_id: str, payload: Estorno, request: Request,
                   db: AsyncSession = Depends(get_db), context: SecurityContext = Depends(require_permission(REGISTRAR))):
    obj = await db.scalar(select(m.RegistroViolencia).where(
        m.RegistroViolencia.id == registro_id, m.RegistroViolencia.ilpi_id == context.ilpi_id,
        m.RegistroViolencia.residente_id == residente_id).with_for_update())
    if obj is None:
        _nao_encontrado()
    # Depois do 404 (outra ILPI segue sem revelar existência) e antes do 409.
    if not pode_estornar_registro_restrito(context, obj.autor_id):
        # Nada foi alterado: o commit da negativa só grava a auditoria e solta a trava.
        await registrar_negativa(db, context, REGISTRAR, request, residente_id)
        raise HTTPException(status_code=403, detail={
            "code": "ESTORNO_SO_AUTOR_OU_RT",
            "message": "Só quem fez o registro ou a RT pode estorná-lo."})
    if obj.estornado_em is not None:
        raise HTTPException(status_code=409, detail={"code": "JA_ESTORNADO", "message": "Este registro já foi estornado."})
    obj.estornado_em, obj.estornado_por, obj.motivo_estorno = datetime.now(timezone.utc), context.user.id, payload.motivo
    _auditar(db, request, context, "registro_violencia.estornado", obj.id, residente_id)
    await db.commit()
    await db.refresh(obj)
    return _saida(obj, context)
