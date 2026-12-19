"""Configuracoes da instituicao (complementar D5): sempre a ILPI da sessao.

Razao social, CNPJ e situacao nao se editam aqui: pertencem ao fluxo da Plataforma.
"""

from __future__ import annotations

from datetime import date
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .audit import add_audit
from . import escalas
from .balanco_hidrico import MEDIDAS_MAXIMO, MedidaRapida, validar_medidas
from .sinais_limites import LimitesSinais
from .security import SecurityContext, require_permission

configuracoes_router = APIRouter(prefix="/configuracoes", tags=["configuracoes"])


class ConfiguracoesUpdate(BaseModel):
    nome_fantasia: Optional[str] = Field(None, max_length=255)
    endereco: Optional[str] = None
    municipio: Optional[str] = Field(None, max_length=255)
    uf: Optional[str] = Field(None, max_length=2)
    telefone: Optional[str] = Field(None, max_length=20)
    email: Optional[EmailStr] = None
    responsavel_legal: Optional[str] = Field(None, max_length=255)
    responsavel_tecnico: Optional[str] = Field(None, max_length=255)
    capacidade: Optional[int] = Field(None, gt=0)
    licenca_sanitaria: Optional[str] = Field(None, max_length=100)
    validade_licenca: Optional[date] = None
    fuso_horario: Optional[str] = Field(None, max_length=64)
    # 048 (#372, P5): janela de tolerancia em minutos; null = nao configurada (sem checagem).
    janela_dose_antes_min: Optional[int] = Field(None, ge=0, le=1440)
    janela_dose_depois_min: Optional[int] = Field(None, ge=0, le=1440)
    janela_cuidado_antes_min: Optional[int] = Field(None, ge=0, le=1440)
    janela_cuidado_depois_min: Optional[int] = Field(None, ge=0, le=1440)
    # 049 (#373, E1.6/P6): faixas de sinais vitais; null = sem faixas.
    limites_sinais_vitais: Optional[LimitesSinais] = None
    # 055 (E4.2, P19): requisitos da admissão; null = a ILPI ainda não definiu.
    documentos_obrigatorios_admissao: Optional[list[str]] = Field(None, max_length=30)
    escalas_obrigatorias_admissao: Optional[list[str]] = Field(None, max_length=10)
    grau_obrigatorio_admissao: Optional[bool] = None
    # 064 (S6.3, #465, D5): hora local em que começa o balanço hídrico de 24 h; null = 07:00.
    balanco_hidrico_hora_inicio: Optional[int] = Field(None, ge=0, le=23)
    # Medidas rápidas do balanço (decisão do PO de 18/12): nome e volume em mL; [] ou null = nenhuma.
    balanco_hidrico_medidas: Optional[list[MedidaRapida]] = Field(None, max_length=MEDIDAS_MAXIMO)

    @field_validator("balanco_hidrico_medidas")
    @classmethod
    def _medidas(cls, v):
        return validar_medidas(v)

    @field_validator("documentos_obrigatorios_admissao")
    @classmethod
    def _documentos(cls, v):
        if v is None:
            return v
        limpos, vistos = [], set()
        for tipo in v:
            tipo = (tipo or "").strip()
            if not tipo:
                continue
            if len(tipo) > 100:
                raise ValueError("Tipo de documento com mais de 100 caracteres")
            if escalas.normalizar(tipo) not in vistos:
                vistos.add(escalas.normalizar(tipo))
                limpos.append(tipo)
        return limpos

    @field_validator("escalas_obrigatorias_admissao")
    @classmethod
    def _escalas(cls, v):
        if v is None:
            return v
        desconhecidas = [c for c in v if escalas.obter(c) is None]
        if desconhecidas:
            raise ValueError("Escala fora do catálogo: " + ", ".join(desconhecidas))
        return list(dict.fromkeys(v))

    @field_validator("*", mode="before")
    @classmethod
    def _vazio_vira_nulo(cls, v):
        if isinstance(v, str):
            return v.strip() or None
        return v

    @field_validator("uf")
    @classmethod
    def _uf(cls, v):
        if v is None:
            return v
        if len(v) != 2 or not v.isalpha():
            raise ValueError("UF invalida")
        return v.upper()

    @field_validator("fuso_horario")
    @classmethod
    def _fuso(cls, v):
        if v is None:
            return v
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("Fuso horario invalido")
        return v


class ConfiguracoesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    razao_social: str
    cnpj: Optional[str] = None
    situacao: str
    nome_fantasia: Optional[str] = None
    endereco: Optional[str] = None
    municipio: Optional[str] = None
    uf: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[str] = None
    responsavel_legal: Optional[str] = None
    responsavel_tecnico: Optional[str] = None
    capacidade: Optional[int] = None
    licenca_sanitaria: Optional[str] = None
    validade_licenca: Optional[date] = None
    fuso_horario: Optional[str] = None
    janela_dose_antes_min: Optional[int] = None
    janela_dose_depois_min: Optional[int] = None
    janela_cuidado_antes_min: Optional[int] = None
    janela_cuidado_depois_min: Optional[int] = None
    limites_sinais_vitais: Optional[dict] = None
    documentos_obrigatorios_admissao: Optional[list[str]] = None
    escalas_obrigatorias_admissao: Optional[list[str]] = None
    grau_obrigatorio_admissao: Optional[bool] = None
    balanco_hidrico_hora_inicio: Optional[int] = None
    balanco_hidrico_medidas: Optional[list[dict]] = None


# 048 (#372): a janela fica em ``parametros_ilpi``; a API expõe tudo num só recurso.
JANELAS = ("janela_dose_antes_min", "janela_dose_depois_min", "janela_cuidado_antes_min", "janela_cuidado_depois_min")
PARAMETROS = (*JANELAS, "limites_sinais_vitais", "documentos_obrigatorios_admissao",
              "escalas_obrigatorias_admissao", "grau_obrigatorio_admissao", "balanco_hidrico_hora_inicio",
              "balanco_hidrico_medidas")


def _resposta(obj: m.Instituicao, params) -> ConfiguracoesResponse:
    resposta = ConfiguracoesResponse.model_validate(obj)
    if params is not None:
        resposta = resposta.model_copy(update={k: getattr(params, k) for k in PARAMETROS})
    return resposta


async def _ilpi(db: AsyncSession, context: SecurityContext) -> m.Instituicao:
    return (await db.execute(select(m.Instituicao).where(m.Instituicao.id == context.ilpi_id))).scalar_one()


@configuracoes_router.get("/", response_model=ConfiguracoesResponse)
async def ler_configuracoes(
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("configuracoes:ler")),
):
    obj = await _ilpi(db, context)
    return _resposta(obj, await db.get(m.ParametrosIlpi, obj.id))


@configuracoes_router.put("/", response_model=ConfiguracoesResponse)
async def atualizar_configuracoes(
    payload: ConfiguracoesUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("configuracoes:atualizar")),
):
    obj = await _ilpi(db, context)
    dados = payload.model_dump(exclude_unset=True)
    if "fuso_horario" in dados and dados["fuso_horario"] is None:
        dados.pop("fuso_horario")  # toda ILPI tem fuso: vazio nao apaga.
    if dados.get("limites_sinais_vitais") is not None:
        dados["limites_sinais_vitais"] = payload.limites_sinais_vitais.model_dump(exclude_none=True) or None
    if "balanco_hidrico_medidas" in dados and not dados["balanco_hidrico_medidas"]:
        dados["balanco_hidrico_medidas"] = None  # lista vazia = nenhuma medida
    params = await db.get(m.ParametrosIlpi, obj.id)
    de_params = {k: dados[k] for k in PARAMETROS if k in dados}
    if de_params and params is None:
        params = m.ParametrosIlpi(ilpi_id=obj.id)
        db.add(params)
    antes = {k: getattr(params if k in PARAMETROS else obj, k, None) for k in dados}
    for k, v in dados.items():
        setattr(params if k in PARAMETROS else obj, k, v)
    add_audit(db, acao="configuracoes.atualizadas", entidade="instituicoes", registro_id=obj.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id,
              valores_anteriores=antes, valores_posteriores=dados, request=request)
    await db.commit()
    await db.refresh(obj)
    return _resposta(obj, await db.get(m.ParametrosIlpi, obj.id))
