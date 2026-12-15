"""Pós-QA E4.4 (P21, P22): anamnese social versionada, ligada à Triagem e ao PIA.

Mesmo padrão do PIA (``pia_versoes``): cada gravação é uma versão nova; a
anterior fica intacta. Registrada pelo Serviço Social
(``anamnese_social:registrar``) e lida pela equipe técnica
(``anamnese_social:ler``).

Só o que não existe em outro lugar: com quem residia, motivo do acolhimento,
hábitos, observação cognitiva, acompanhamento médico e considerações. Não
repete ABVDs (Katz), alergias, medicação, mobilidade e quedas, nem assinatura
e data: autor, data e registro no conselho (CRESS) vêm da sessão e do cadastro
do funcionário, gravados na versão para a ficha impressa (E4.6). Audição,
visão, dentição e fraldas ficam na Enfermagem (P22).

P21: anamnese ausente vira pendência da Triagem, sem travar a admissão.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .audit import add_audit
from .security import RESOURCE_NOT_FOUND, SecurityContext, require_ilpi_context, require_permission
from .vinculo_medico import exigir_vinculo_medico

router = APIRouter(prefix="/residentes", tags=["anamnese-social"], dependencies=[Depends(require_ilpi_context)])

LER, REGISTRAR = "anamnese_social:ler", "anamnese_social:registrar"
CAMPOS = ("com_quem_residia", "motivo_acolhimento", "habitos", "observacao_cognitiva", "acompanhamento_medico",
          "consideracoes")


class AnamneseNova(BaseModel):
    model_config = ConfigDict(extra="forbid")
    com_quem_residia: Optional[str] = Field(None, max_length=4000)
    motivo_acolhimento: Optional[str] = Field(None, max_length=4000)
    habitos: Optional[str] = Field(None, max_length=4000)
    observacao_cognitiva: Optional[str] = Field(None, max_length=4000)
    acompanhamento_medico: Optional[str] = Field(None, max_length=4000)
    consideracoes: Optional[str] = Field(None, max_length=4000)

    @field_validator(*CAMPOS, mode="before")
    @classmethod
    def _vazio(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _algo(self):
        if not any(getattr(self, c) for c in CAMPOS):
            raise ValueError("Preencha ao menos um campo da anamnese")
        return self


class AnamneseSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    residente_id: str
    versao: int
    com_quem_residia: Optional[str] = None
    motivo_acolhimento: Optional[str] = None
    habitos: Optional[str] = None
    observacao_cognitiva: Optional[str] = None
    acompanhamento_medico: Optional[str] = None
    consideracoes: Optional[str] = None
    autor_nome: str
    autor_registro: Optional[str] = None
    created_at: datetime


def _nao_encontrado():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})


async def _residente(db, residente_id, context, request):
    if await db.scalar(select(m.Residente.id).where(m.Residente.id == residente_id,
                                                    m.Residente.instituicao_id == context.ilpi_id)) is None:
        _nao_encontrado()
    await exigir_vinculo_medico(db, context, residente_id, request)


async def registro_no_conselho(db, context) -> Optional[str]:
    """"CRESS 12345/SP", do cadastro do funcionário da sessão (nunca do payload)."""
    f = await db.scalar(select(m.Funcionario).where(
        m.Funcionario.ilpi_id == context.ilpi_id, m.Funcionario.usuario_id == context.user.id,
    ).order_by(m.Funcionario.created_at.desc()).limit(1))
    if f is None or not f.numero_conselho:
        return None
    partes = [p for p in ((f.conselho_profissional or "").strip(), f.numero_conselho.strip()) if p]
    texto = " ".join(partes)
    return f"{texto}/{f.uf_conselho.strip()}" if f.uf_conselho else texto


async def existe_anamnese(db, ilpi_id: str, residente_id: str) -> bool:
    return await db.scalar(select(m.AnamneseSocial.id).where(
        m.AnamneseSocial.ilpi_id == ilpi_id, m.AnamneseSocial.residente_id == residente_id).limit(1)) is not None


@router.get("/{residente_id}/anamnese-social", response_model=list[AnamneseSaida])
async def versoes(residente_id: str, request: Request, db: AsyncSession = Depends(get_db),
                  context: SecurityContext = Depends(require_permission(LER))):
    """Versões da anamnese, da vigente (a de maior número) para a mais antiga."""
    await _residente(db, residente_id, context, request)
    return (await db.scalars(select(m.AnamneseSocial).where(
        m.AnamneseSocial.ilpi_id == context.ilpi_id, m.AnamneseSocial.residente_id == residente_id,
    ).order_by(m.AnamneseSocial.versao.desc()))).all()


@router.post("/{residente_id}/anamnese-social", response_model=AnamneseSaida, status_code=201)
async def nova_versao(residente_id: str, payload: AnamneseNova, request: Request, db: AsyncSession = Depends(get_db),
                      context: SecurityContext = Depends(require_permission(REGISTRAR))):
    await _residente(db, residente_id, context, request)
    atual = await db.scalar(select(func.max(m.AnamneseSocial.versao)).where(
        m.AnamneseSocial.ilpi_id == context.ilpi_id, m.AnamneseSocial.residente_id == residente_id))
    obj = m.AnamneseSocial(**payload.model_dump(), residente_id=residente_id, ilpi_id=context.ilpi_id,
                           versao=(atual or 0) + 1, autor_id=context.user.id, autor_nome=context.user.nome,
                           autor_registro=await registro_no_conselho(db, context))
    db.add(obj)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail={
            "code": "ANAMNESE_CONCORRENTE",
            "message": "Outra versão da anamnese foi salva agora. Recarregue e confira antes de salvar."})
    add_audit(db, acao="anamnese_social.versao_criada", entidade="anamneses_sociais", registro_id=obj.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id,
              valores_posteriores={"residente_id": residente_id, "versao": obj.versao}, request=request)
    await db.commit()
    await db.refresh(obj)
    return obj
