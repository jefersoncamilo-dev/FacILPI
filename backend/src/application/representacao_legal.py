"""Pós-QA E4.3 (D3; P20): responsável, representação legal e curatela.

Representação legal em tabela própria e versionada (056). Registrar uma nova
encerra a vigente e aponta para ela: nada é sobrescrito nem apagado.

Quem vê o quê (E4.3, feedback "Anamnese social"):
- ``representacao_legal:ler``: a equipe vê quem responde e por quê (situação,
  curador, marcações). Sem selo de "interditado": a tela mostra os limites.
- ``representacao_legal:ler_detalhes``: data da decisão, vara ou comarca,
  número do processo, observações e documento. Só Serviço Social, RT e Gestor.
  Quem não tem a chave não recebe esses campos nem pela API.
- ``representacao_legal:registrar``: Serviço Social, RT e o Gestor (que recebe
  toda chave concedível). O Administrativo só lê.

P20: rótulos neutros, sem texto jurídico. "Saúde" é só "familiar que acompanha
a saúde", não poder de decisão.

Os documentos dos tipos de representação (``TIPOS_DOCUMENTO``) seguem o mesmo
fluxo de anexo e validação da admissão, mas só aparecem em /documentos para
quem tem ``representacao_legal:ler_detalhes`` (``documento_restrito``).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from . import escalas
from .audit import add_audit
from .security import PERMISSION_DENIED, RESOURCE_NOT_FOUND, SecurityContext, require_ilpi_context, require_permission
from .vinculo_medico import exigir_vinculo_medico

router = APIRouter(prefix="/residentes", tags=["representacao-legal"], dependencies=[Depends(require_ilpi_context)])

LER, LER_DETALHES, REGISTRAR = ("representacao_legal:ler", "representacao_legal:ler_detalhes",
                                "representacao_legal:registrar")
SITUACOES = ("nao_tem", "tem", "em_processo", "nao_informado")
SEM_REPRESENTACAO = ("nao_tem", "nao_informado")
# Tipos de documento da representação (E4.3). Comparação sem acento e sem caixa.
TIPOS_DOCUMENTO = ("Termo ou certidão de curatela", "Decisão judicial", "Procuração", "Documento do curador",
                   "Laudo de deficiência")
_TIPOS_NORMALIZADOS = frozenset(escalas.normalizar(t) for t in TIPOS_DOCUMENTO)


# Grafias aceitas no filtro SQL (minúsculas, com e sem acento). A gravação
# grava sempre o rótulo canônico (``tipo_canonico``), então o filtro casa.
_TIPOS_SQL = tuple(sorted({v for t in TIPOS_DOCUMENTO for v in (t.lower(), escalas.normalizar(t))}))


def documento_restrito(tipo: str | None) -> bool:
    return escalas.normalizar(tipo or "") in _TIPOS_NORMALIZADOS


def tipo_canonico(tipo: str) -> str:
    """Tipo de representação em qualquer grafia vira o rótulo do catálogo."""
    alvo = escalas.normalizar(tipo or "")
    return next((t for t in TIPOS_DOCUMENTO if escalas.normalizar(t) == alvo), tipo)


def ve_detalhes(context) -> bool:
    return LER_DETALHES in getattr(context, "permission_keys", ())


def ocultar_documentos_restritos(query, context):
    """E4.3: sem ``ler_detalhes``, documentos de representação não aparecem."""
    if ve_detalhes(context):
        return query
    return query.where(or_(m.Documento.tipo.is_(None),
                           func.lower(func.trim(m.Documento.tipo)).not_in(_TIPOS_SQL)))


def documento_visivel(context, doc) -> bool:
    return ve_detalhes(context) or not documento_restrito(getattr(doc, "tipo", None))


async def preparar_documento(db, context, data: dict) -> None:
    """Gravar documento de representação exige ``ler_detalhes`` (403 sem ela)."""
    tipo = data.get("tipo")
    if not tipo or not documento_restrito(tipo):
        return
    if not ve_detalhes(context):
        raise HTTPException(status_code=403, detail={
            "code": PERMISSION_DENIED,
            "message": "Documentos de representação legal são cadastrados pelo Serviço Social, RT ou Gestor"})
    data["tipo"] = tipo_canonico(tipo.strip())


def _agora():
    return datetime.now(timezone.utc)


def _nao_encontrado():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})


def _invalido(mensagem: str):
    raise HTTPException(status_code=422, detail={"code": "REPRESENTACAO_INVALIDA", "message": mensagem})


class RepresentacaoNova(BaseModel):
    model_config = ConfigDict(extra="forbid")
    situacao: Literal["nao_tem", "tem", "em_processo", "nao_informado"]
    curador_familiar_id: Optional[str] = Field(None, max_length=36)
    responde_acompanhamento: bool = False
    responde_beneficios: bool = False
    responde_bancario: bool = False
    acompanha_saude: bool = False
    data_decisao: Optional[date] = None
    vara_comarca: Optional[str] = Field(None, max_length=255)
    numero_processo: Optional[str] = Field(None, max_length=100)
    observacoes: Optional[str] = Field(None, max_length=4000)
    documento_id: Optional[str] = Field(None, max_length=36)

    @field_validator("curador_familiar_id", "vara_comarca", "numero_processo", "observacoes", "documento_id",
                     mode="before")
    @classmethod
    def _vazio(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v

    @field_validator("data_decisao")
    @classmethod
    def _passada(cls, v):
        if v is not None and v > date.today():
            raise ValueError("A data da decisão não pode ser futura")
        return v

    @model_validator(mode="after")
    def _coerente(self):
        marcacoes = (self.responde_acompanhamento, self.responde_beneficios, self.responde_bancario, self.acompanha_saude)
        if self.situacao in SEM_REPRESENTACAO:
            if self.curador_familiar_id or any(marcacoes) or self.data_decisao or self.vara_comarca \
                    or self.numero_processo or self.documento_id:
                raise ValueError("Sem representação legal, não informe curador, marcações nem processo")
        elif self.situacao == "tem" and not self.curador_familiar_id:
            raise ValueError("Escolha o familiar que é o curador")
        return self


async def _residente(db, residente_id, context, request):
    if await db.scalar(select(m.Residente.id).where(m.Residente.id == residente_id,
                                                    m.Residente.instituicao_id == context.ilpi_id)) is None:
        _nao_encontrado()
    await exigir_vinculo_medico(db, context, residente_id, request)


async def _nomes(db, ids):
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict((await db.execute(select(m.User.id, m.User.nome).where(m.User.id.in_(ids)))).all())


async def _serializar(db, context, itens):
    curadores = {}
    ids = {r.curador_familiar_id for r in itens if r.curador_familiar_id}
    if ids:
        for f in (await db.scalars(select(m.Familiar).where(m.Familiar.id.in_(ids),
                                                            m.Familiar.ilpi_id == context.ilpi_id))).all():
            curadores[f.id] = {"id": f.id, "nome": f.nome, "parentesco": f.parentesco}
    nomes = await _nomes(db, {r.criado_por for r in itens} | {r.encerrado_por for r in itens})
    docs = {}
    detalhes = ve_detalhes(context)
    doc_ids = {r.documento_id for r in itens if r.documento_id}
    if detalhes and doc_ids:
        for d in (await db.scalars(select(m.Documento).where(m.Documento.id.in_(doc_ids),
                                                             m.Documento.instituicao_id == context.ilpi_id))).all():
            docs[d.id] = {"id": d.id, "tipo": d.tipo, "situacao": d.situacao, "arquivo_presente": bool(d.arquivo)}
    saida = []
    for r in itens:
        item = {
            "id": r.id, "residente_id": r.residente_id, "situacao": r.situacao, "registro": r.registro,
            "curador": curadores.get(r.curador_familiar_id),
            "responde": {"acompanhamento": r.responde_acompanhamento, "beneficios": r.responde_beneficios,
                         "bancario": r.responde_bancario, "saude": r.acompanha_saude},
            "criado_em": r.criado_em, "criado_por_nome": nomes.get(r.criado_por),
            "encerrado_em": r.encerrado_em, "encerrado_por_nome": nomes.get(r.encerrado_por),
            "substitui_id": r.substitui_id,
            # E4.3: processo, vara e documento só para Serviço Social, RT e Gestor.
            "detalhes": {"data_decisao": r.data_decisao, "vara_comarca": r.vara_comarca,
                         "numero_processo": r.numero_processo, "observacoes": r.observacoes,
                         "documento": docs.get(r.documento_id)} if detalhes else None,
        }
        saida.append(item)
    return saida


async def _historico(db, residente_id, context):
    return (await db.scalars(select(m.RepresentacaoLegal).where(
        m.RepresentacaoLegal.ilpi_id == context.ilpi_id, m.RepresentacaoLegal.residente_id == residente_id,
    ).order_by(m.RepresentacaoLegal.criado_em.desc(), m.RepresentacaoLegal.id))).all()


@router.get("/{residente_id}/representacao-legal")
async def ler(residente_id: str, request: Request, db: AsyncSession = Depends(get_db),
              context: SecurityContext = Depends(require_permission(LER))):
    await _residente(db, residente_id, context, request)
    itens = await _serializar(db, context, await _historico(db, residente_id, context))
    vigente = next((i for i in itens if i["registro"] == "vigente"), None)
    return {"vigente": vigente, "historico": itens, "detalhes_visiveis": ve_detalhes(context)}


@router.post("/{residente_id}/representacao-legal", status_code=201)
async def registrar(residente_id: str, payload: RepresentacaoNova, request: Request,
                    db: AsyncSession = Depends(get_db),
                    context: SecurityContext = Depends(require_permission(REGISTRAR))):
    await _residente(db, residente_id, context, request)
    if payload.curador_familiar_id is not None and await db.scalar(select(m.Familiar.id).where(
            m.Familiar.id == payload.curador_familiar_id, m.Familiar.ilpi_id == context.ilpi_id,
            m.Familiar.residente_id == residente_id)) is None:
        _invalido("O curador precisa ser um familiar já cadastrado deste residente")
    if payload.documento_id is not None:
        doc = await db.scalar(select(m.Documento).where(
            m.Documento.id == payload.documento_id, m.Documento.instituicao_id == context.ilpi_id,
            m.Documento.residente_id == residente_id))
        if doc is None:
            _invalido("O documento precisa ser deste residente")
        if not documento_restrito(doc.tipo):
            _invalido("Vincule um documento de representação: " + ", ".join(TIPOS_DOCUMENTO))
    # Trava a vigente: duas mudanças ao mesmo tempo não deixam duas vigentes
    # (o índice único parcial também recusa).
    anterior = await db.scalar(select(m.RepresentacaoLegal).where(
        m.RepresentacaoLegal.ilpi_id == context.ilpi_id, m.RepresentacaoLegal.residente_id == residente_id,
        m.RepresentacaoLegal.registro == "vigente").with_for_update())
    agora = _agora()
    if anterior is not None:
        anterior.registro, anterior.encerrado_em, anterior.encerrado_por = "encerrada", agora, context.user.id
        await db.flush()
    nova = m.RepresentacaoLegal(ilpi_id=context.ilpi_id, residente_id=residente_id, registro="vigente",
                                substitui_id=anterior.id if anterior else None, criado_por=context.user.id,
                                criado_em=agora, **payload.model_dump())
    db.add(nova)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail={
            "code": "REPRESENTACAO_CONCORRENTE",
            "message": "A representação legal mudou enquanto você registrava. Recarregue e confira."})
    # A auditoria guarda o registro inteiro: quem audita (Gestor) vê os detalhes.
    add_audit(db, acao="representacao_legal.registrada", entidade="representacoes_legais", registro_id=nova.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id,
              valores_anteriores={"id": anterior.id, "situacao": anterior.situacao} if anterior else None,
              valores_posteriores={**payload.model_dump(mode="json"), "residente_id": residente_id,
                                   "substitui_id": nova.substitui_id}, request=request)
    await db.commit()
    return (await _serializar(db, context, [nova]))[0]
