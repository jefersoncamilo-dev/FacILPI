"""D.4: Prontuario Longitudinal como PROJECAO read-only.

Sem tabela propria, sem copia de fatos, sem duplicacao.
Origens oficiais: avaliacoes, graus_dependencia, sinais_vitais,
intercorrencias, prescricoes (transicoes efetivadas), administracoes,
planos_cuidados (aprovado/vigente/encerrado/substituido), execucoes_cuidado,
ocupacao_historico, ausencias. Documentos adiados.
RBAC por origem (sem prontuario:ler). Tenant via SecurityContext.ilpi_id.
Paginacao keyset real em SQL (WHERE < cursor, ORDER BY, LIMIT), ordenador
(ocorrido_em, registrado_em, origem, registro_id, tipo) DESC.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .security import (
    RESOURCE_NOT_FOUND,
    PERMISSION_DENIED,
    SecurityContext,
    ensure_same_tenant,
    get_security_context,
    require_ilpi_context,
)
from . import cuidado_detalhes
from .pais import registro_profissional
from .audit import add_audit
from .vinculo_medico import exigir_vinculo_medico
from .tempo import fuso_da_ilpi

# E3.7 (D56, D53): a linha do tempo diz o que foi feito, o resultado e para qual
# horário (quem fez vem em `autor_nome`). Sem código e com acento.
RESULTADO_CUIDADO = {"executada": "feito", "recusada": "recusado", "omitida": "não realizado"}
RESULTADO_DOSE = {"administrada": "administrada", "recusada": "recusada", "omitida": "não administrada"}
ROTULO_SITUACAO = {"em_elaboracao": "em elaboração", "em_revisao": "em revisão", "substituido": "substituído",
                   "substituida": "substituída", "nao_realizada": "não realizada"}


def _rotulo(valor) -> str:
    return ROTULO_SITUACAO.get(valor, str(valor or "").replace("_", " "))


def _hora(instante, fuso) -> str | None:
    return _utc(instante).astimezone(fuso).strftime("%H:%M") if instante else None


def resumo_execucao(descricao, r, previsto, fuso) -> str:
    """'Almoço: feito, 50%, previsto às 12:00' / 'Banho: recusado, motivo: febre, previsto às 08:00'."""
    partes = [f"{descricao or 'Cuidado'}: {RESULTADO_CUIDADO.get(r.resultado, r.resultado)}"]
    if r.percentual_consumido is not None:
        partes.append(f"{r.percentual_consumido}%")
    # S6.1 (#464): campos rapidos ("com diurese, urina clara"); so descricao, nenhuma classificacao.
    partes.extend(cuidado_detalhes.resumo(getattr(r, "detalhes", None)))
    if r.justificativa:
        partes.append(f"motivo: {r.justificativa}")
    if previsto is not None:
        partes.append(f"previsto às {_hora(previsto, fuso)}")
    return ", ".join(partes)


def resumo_administracao(prescricao, r, previsto, fuso) -> str:
    """'Paracetamol 500 mg (1 cp): administrada, dose das 08:00'."""
    snap = (getattr(prescricao, "medicamento_snapshot", None) or {}) if prescricao is not None else {}
    nome = " ".join(x for x in (snap.get("nome"), snap.get("concentracao")) if x) or "Medicamento"
    dose = " ".join(str(x) for x in (getattr(prescricao, "dose", None), getattr(prescricao, "unidade", None)) if x)
    partes = [f"{nome}{f' ({dose})' if dose else ''}: {RESULTADO_DOSE.get(r.resultado, r.resultado)}"]
    if r.justificativa:
        partes.append(f"motivo: {r.justificativa}")
    if previsto is not None:
        partes.append(f"dose das {_hora(previsto, fuso)}")
    return ", ".join(partes)

prontuario_router = APIRouter(prefix="/residentes", tags=["prontuario"], dependencies=[Depends(require_ilpi_context)])

ORIGEM_PERMISSION = {
    "avaliacao": "avaliacoes:ler",
    "grau_dependencia": "grau_dependencia:ler",
    "sinal_vital": "sinais_vitais:ler",
    "intercorrencia": "intercorrencias:ler",
    "prescricao": "prescricoes:ler",
    "administracao": "administracoes:ler",
    "pais": "planos_cuidados:ler",
    "execucao_cuidado": "execucoes:ler",
    "ocupacao": "quartos_leitos:ler",
    "ausencia": "ausencias:ler",
    # N2 (030): saida do residente (obito, transferencia, desligamento, retorno).
    "saida": "residentes:ler",
    # S6.3 (#465, D15): fechamento do balanço hídrico de 24 h (os registros um a um ficam no cartão).
    "balanco_hidrico": "balanco_hidrico:ler",
}

ORIGEM_CATEGORIA = {
    "avaliacao": "clinico",
    "grau_dependencia": "assistencia",
    "sinal_vital": "clinico",
    "intercorrencia": "clinico",
    "prescricao": "medicacao",
    "administracao": "medicacao",
    "pais": "assistencia",
    "execucao_cuidado": "assistencia",
    "ocupacao": "administrativo",
    "ausencia": "administrativo",
    "saida": "administrativo",
    "balanco_hidrico": "clinico",
}

EFFECTIVE_PAIS_STATES = {"aprovado", "vigente", "encerrado", "substituido"}


def _resumo_pais(r) -> str:
    """#473: com a foto do aprovador, a Linha do tempo diz quem aprovou, como era no ato."""
    texto = f"PAIS versão {r.versao}: {_rotulo(r.situacao)}"
    nome = getattr(r, "aprovador_snapshot_nome", None)
    if not nome:
        return texto
    registro = registro_profissional(r.aprovador_snapshot_conselho, r.aprovador_snapshot_numero, r.aprovador_snapshot_uf)
    return f"{texto}, aprovado por {nome}" + (f" ({registro})" if registro else "")

PRESCRICAO_TRANSICOES = (
    ("ativado_em", "ativada", "ativa"),
    ("suspenso_em", "suspensa", "suspensa"),
    ("substituido_em", "substituida", "substituida"),
    ("encerrado_em", "encerrada", "encerrada"),
)


def _utc(v: Optional[datetime]) -> Optional[datetime]:
    if v is None:
        return None
    if v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v.astimezone(timezone.utc)


# #163: `avaliacoes.data` e `sinais_vitais.data` aceitam nulo no banco (migration
# 001; a API sempre grava a data, mas linhas antigas podem nao ter). A mesma
# expressao entra na ordenacao, no filtro do cursor, nos filtros de periodo e no
# evento devolvido, para a linha sem data ir ao fim da linha do tempo sem sumir.
DATA_AUSENTE = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _data_ou_ausente(col):
    return func.coalesce(col, literal(DATA_AUSENTE, type_=col.type))


CursorTuple = tuple[datetime, datetime, str, str, str]


def _cursor_invalid() -> HTTPException:
    return HTTPException(status_code=400, detail={"code": "CURSOR_INVALIDO", "message": "Cursor invalido"})


def _parse_cursor(cursor: Optional[str]) -> Optional[CursorTuple]:
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded).decode())
        if not isinstance(data, dict):
            raise ValueError("cursor payload invalido")
        for key in ("origem", "registro_id", "tipo"):
            value = data.get(key)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{key} invalido")
        for key in ("ocorrido_em", "registrado_em"):
            if not isinstance(data.get(key), str):
                raise ValueError(f"{key} invalido")
        ocorr = datetime.fromisoformat(data["ocorrido_em"].replace("Z", "+00:00"))
        reg = datetime.fromisoformat(data["registrado_em"].replace("Z", "+00:00"))
        if ocorr.tzinfo is None:
            ocorr = ocorr.replace(tzinfo=timezone.utc)
        if reg.tzinfo is None:
            reg = reg.replace(tzinfo=timezone.utc)
        return (ocorr, reg, data["origem"], data["registro_id"], data["tipo"])
    except Exception:
        raise _cursor_invalid()


def _encode_cursor(ocorr: datetime, reg: datetime, origem: str, registro_id: str, tipo: str) -> str:
    payload = {
        "ocorrido_em": ocorr.isoformat(),
        "registrado_em": reg.isoformat(),
        "origem": origem,
        "registro_id": registro_id,
        "tipo": tipo,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _keyset_predicate(ocorr_col, reg_col, id_col, origem_const: str, tipo_const: str, cursor: CursorTuple):
    co, cr, cg, cid, ct = cursor
    if origem_const < cg:
        return or_(ocorr_col < co, and_(ocorr_col == co, reg_col <= cr))
    if origem_const > cg:
        return or_(ocorr_col < co, and_(ocorr_col == co, reg_col < cr))
    # origem_const == cg: desempate por registro_id, com folga se o tipo desta
    # sub-query ja e conhecido como "menor" que o tipo do cursor.
    id_op = (id_col <= cid) if tipo_const < ct else (id_col < cid)
    return or_(
        ocorr_col < co,
        and_(ocorr_col == co, reg_col < cr),
        and_(ocorr_col == co, reg_col == cr, id_op),
    )


class ProntuarioEvento(BaseModel):
    origem: str
    categoria: str
    tipo: str
    registro_id: str
    residente_id: str
    ocorrido_em: datetime
    registrado_em: Optional[datetime] = None
    autor_id: Optional[str] = None
    autor_nome: Optional[str] = None
    resumo: str
    situacao: Optional[str] = None
    estornado: bool = False
    substituido: bool = False
    substituido_por: Optional[str] = None
    substituto: bool = False
    substitui_id: Optional[str] = None
    motivo_estorno: Optional[str] = None
    link: Optional[str] = None


class ProntuarioResponse(BaseModel):
    items: list[ProntuarioEvento]
    next_cursor: Optional[str] = None
    has_more: bool = False


def _event(
    ocorrido_em,
    registrado_em,
    origem,
    tipo,
    categoria,
    registro_id,
    residente_id,
    autor_id,
    resumo,
    situacao,
    link=None,
    autor_texto=None,
    estornado=False,
    substituido=False,
    substituido_por=None,
    substituto=False,
    substitui_id=None,
    motivo_estorno=None,
):
    return {
        "origem": origem,
        "categoria": categoria,
        "tipo": tipo,
        "registro_id": registro_id,
        "residente_id": residente_id,
        "ocorrido_em": _utc(ocorrido_em),
        "registrado_em": _utc(registrado_em) if registrado_em is not None else _utc(ocorrido_em),
        "autor_id": autor_id,
        "autor_texto": autor_texto,
        "resumo": resumo,
        "situacao": situacao,
        "estornado": estornado,
        "substituido": substituido,
        "substituido_por": substituido_por,
        "substituto": substituto,
        "substitui_id": substitui_id,
        "motivo_estorno": motivo_estorno,
        "link": link,
    }


async def _substituidos_por(db, model, tenant, residente_id, ids):
    """#339: id do substituto de cada registro estornado da pagina (avaliacao, sinal vital).

    So registro estornado tem substituto: sem estornado na pagina, nao consulta.
    """
    if not ids:
        return {}
    succ = (await db.execute(select(model.id, model.substitui_id).where(
        model.ilpi_id == tenant, model.residente_id == residente_id, model.substitui_id.in_(ids),
    ))).all()
    return {x.substitui_id: x.id for x in succ}


def _marcas_estorno(r, substituido_por_map):
    return dict(
        estornado=r.estornado_em is not None,
        motivo_estorno=r.motivo_estorno,
        substituto=r.substitui_id is not None,
        substitui_id=r.substitui_id,
        substituido=r.id in substituido_por_map,
        substituido_por=substituido_por_map.get(r.id),
    )


def _apply_keyset(q, ocorr_col, reg_col, id_col, origem_const, tipo_const, cursor_tuple, limit):
    if cursor_tuple is not None:
        q = q.where(_keyset_predicate(ocorr_col, reg_col, id_col, origem_const, tipo_const, cursor_tuple))
    return q.order_by(ocorr_col.desc(), reg_col.desc(), id_col.desc()).limit(limit + 1)


@prontuario_router.get("/{residente_id}/prontuario", response_model=ProntuarioResponse)
async def get_prontuario(
    residente_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(get_security_context),
    origem: Optional[str] = Query(None),
    categoria: Optional[str] = Query(None),
    desde: Optional[datetime] = Query(None),
    ate: Optional[datetime] = Query(None),
    situacao: Optional[str] = Query(None),
    incluir_movimentacoes: bool = Query(True),
    limit: int = Query(20, ge=1, le=100),
    cursor: Optional[str] = Query(None),
):
    # Platform bloqueado
    if context.scope != "ilpi" or context.ilpi_id is None:
        raise HTTPException(status_code=403, detail={"code": PERMISSION_DENIED, "message": "Permissao nao autorizada"})

    # Tenant residente. PH02-02 (#70): o tenant entra na PROPRIA consulta, de modo
    # que id inexistente e id de outra ILPI percorrem o mesmo caminho e recebem a
    # mesma resposta. Antes a busca era global e a comparacao de tenant vinha
    # depois, com mensagens diferentes em cada ramo: o corpo do 404 revelava que o
    # residente existia em outra instituicao.
    residente = (await db.execute(select(m.Residente).where(
        m.Residente.id == residente_id,
        m.Residente.instituicao_id == context.ilpi_id,
    ))).scalar_one_or_none()
    if residente is None:
        raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})
    # Defesa em profundidade: inalcancavel com o filtro acima.
    ensure_same_tenant(context, residente.instituicao_id)
    # E2.2 (#383): o Medico so abre o prontuario de quem acompanha.
    await exigir_vinculo_medico(db, context, residente.id, request)

    # Validacao de datas
    if desde is not None and ate is not None:
        d = _utc(desde)
        a = _utc(ate)
        if d and a and d > a:
            raise HTTPException(status_code=422, detail="Intervalo de consulta invalido")
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="Limit invalido")

    # RBAC por origem
    allowed = set()
    for ori, perm in ORIGEM_PERMISSION.items():
        if perm in context.permission_keys:
            allowed.add(ori)
    # filtra por incluir_movimentacoes
    if not incluir_movimentacoes:
        allowed.discard("ocupacao")
        allowed.discard("ausencia")
    if origem is not None:
        if origem not in ORIGEM_PERMISSION:
            raise HTTPException(status_code=422, detail=f"Origem invalida: {origem}")
        if origem not in allowed:
            raise HTTPException(status_code=403, detail={"code": PERMISSION_DENIED, "message": "Permissao nao autorizada"})
        allowed = {origem}
    if categoria is not None:
        allowed = {o for o in allowed if ORIGEM_CATEGORIA.get(o) == categoria}
        if not allowed and categoria not in set(ORIGEM_CATEGORIA.values()):
            raise HTTPException(status_code=422, detail=f"Categoria invalida: {categoria}")
    if not allowed:
        raise HTTPException(status_code=403, detail={"code": PERMISSION_DENIED, "message": "Permissao nao autorizada"})

    cursor_tuple = _parse_cursor(cursor)
    tenant = context.ilpi_id
    events: list[dict[str, Any]] = []

    # Avaliacoes
    if "avaliacao" in allowed:
        data_col = _data_ou_ausente(m.Avaliacao.data)
        q = select(m.Avaliacao).where(m.Avaliacao.ilpi_id == tenant, m.Avaliacao.residente_id == residente_id)
        if desde is not None:
            q = q.where(data_col >= _utc(desde))
        if ate is not None:
            q = q.where(data_col <= _utc(ate))
        if situacao is not None:
            q = q.where(or_(m.Avaliacao.tipo == situacao, m.Avaliacao.classificacao == situacao))
        q = _apply_keyset(q, data_col, data_col, m.Avaliacao.id, "avaliacao", "avaliacao", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        substituido_por_map = await _substituidos_por(db, m.Avaliacao, tenant, residente_id, [r.id for r in rows if r.estornado_em is not None])
        for r in rows:
            ocorr = _utc(r.data) or DATA_AUSENTE
            events.append(_event(
                ocorrido_em=ocorr,
                registrado_em=ocorr,
                origem="avaliacao",
                tipo="avaliacao",
                categoria=ORIGEM_CATEGORIA["avaliacao"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.autor_id,
                autor_texto=r.profissional,
                resumo=f"Avaliação {r.tipo}" + (f": {r.classificacao}" if r.classificacao else ""),
                situacao=r.classificacao or r.tipo,
                **_marcas_estorno(r, substituido_por_map),
            ))

    # Grau dependencia
    if "grau_dependencia" in allowed:
        q = select(m.GrauDependencia).where(m.GrauDependencia.ilpi_id == tenant, m.GrauDependencia.residente_id == residente_id)
        if desde is not None:
            q = q.where(m.GrauDependencia.confirmado_em >= _utc(desde))
        if ate is not None:
            q = q.where(m.GrauDependencia.confirmado_em <= _utc(ate))
        if situacao is not None:
            q = q.where(m.GrauDependencia.situacao == situacao)
        q = _apply_keyset(q, m.GrauDependencia.confirmado_em, m.GrauDependencia.created_at, m.GrauDependencia.id, "grau_dependencia", "grau_dependencia", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        for r in rows:
            events.append(_event(
                ocorrido_em=_utc(r.confirmado_em),
                registrado_em=_utc(r.created_at),
                origem="grau_dependencia",
                tipo="grau_dependencia",
                categoria=ORIGEM_CATEGORIA["grau_dependencia"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.confirmado_por,
                resumo=f"Grau de dependência: {r.classificacao} ({_rotulo(r.situacao)})",
                situacao=r.situacao,
                link=None,
                estornado=r.situacao == "revogado",
                substituido=r.situacao == "substituido",
                substituido_por=r.superseded_by,
                motivo_estorno=r.motivo_revogacao if r.situacao == "revogado" else None,
            ))

    # Sinais vitais
    if "sinal_vital" in allowed:
        data_col = _data_ou_ausente(m.SinalVital.data)
        q = select(m.SinalVital).where(m.SinalVital.ilpi_id == tenant, m.SinalVital.residente_id == residente_id)
        if desde is not None:
            q = q.where(data_col >= _utc(desde))
        if ate is not None:
            q = q.where(data_col <= _utc(ate))
        if situacao is not None:
            # sinais vitais nao tem conceito de situacao: filtro nunca casa
            q = q.where(m.SinalVital.id == "__none__")
        q = _apply_keyset(q, data_col, data_col, m.SinalVital.id, "sinal_vital", "sinal_vital", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        substituido_por_map = await _substituidos_por(db, m.SinalVital, tenant, residente_id, [r.id for r in rows if r.estornado_em is not None])
        for r in rows:
            ocorr = _utc(r.data) or DATA_AUSENTE
            # Revalidacao 16/12: texto para a equipe ("temperatura 36,5 °C"),
            # nao a abreviacao tecnica "T:36.5" / "PA:184/88".
            parts = []
            if r.temperatura is not None:
                parts.append(f"temperatura {r.temperatura:g} °C".replace(".", ","))
            if r.pressao_sistolica is not None:
                pa = f"{r.pressao_sistolica}/{r.pressao_diastolica}" if r.pressao_diastolica is not None else f"{r.pressao_sistolica}"
                parts.append(f"PA {pa} mmHg")
            resumo = "Sinais vitais: " + ", ".join(parts) if parts else "Sinais vitais"
            events.append(_event(
                ocorrido_em=ocorr,
                registrado_em=ocorr,
                origem="sinal_vital",
                tipo="sinal_vital",
                categoria=ORIGEM_CATEGORIA["sinal_vital"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.autor_id,
                autor_texto=r.profissional,
                resumo=resumo,
                situacao=None,
                **_marcas_estorno(r, substituido_por_map),
            ))

    # Intercorrencias
    if "intercorrencia" in allowed:
        q = select(m.Intercorrencia).where(m.Intercorrencia.ilpi_id == tenant, m.Intercorrencia.residente_id == residente_id)
        # B1: janela e ordenacao passam a usar a hora do evento; `data` fica
        # apenas como registrado_em. Cursores emitidos antes da 019 para esta
        # origem deixam de ser comparaveis — ver CURSOR_IMPACT no handoff.
        if desde is not None:
            q = q.where(m.Intercorrencia.ocorrido_em >= _utc(desde))
        if ate is not None:
            q = q.where(m.Intercorrencia.ocorrido_em <= _utc(ate))
        if situacao is not None:
            q = q.where(m.Intercorrencia.situacao == situacao)
        q = _apply_keyset(q, m.Intercorrencia.ocorrido_em, m.Intercorrencia.data, m.Intercorrencia.id, "intercorrencia", "intercorrencia", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        # #339: estornada continua no historico, marcada; o substituto aparece como registro proprio.
        substituido_por_map = await _substituidos_por(db, m.Intercorrencia, tenant, residente_id, [r.id for r in rows if r.estornado_em is not None])
        for r in rows:
            events.append(_event(
                ocorrido_em=_utc(r.ocorrido_em),
                registrado_em=_utc(r.data),
                origem="intercorrencia",
                tipo="intercorrencia",
                categoria=ORIGEM_CATEGORIA["intercorrencia"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.autor_id,
                autor_texto=r.responsavel,
                resumo=f"Intercorrência: {r.tipo} ({_rotulo(r.situacao)})",
                situacao=r.situacao,
                **_marcas_estorno(r, substituido_por_map),
            ))

    # Prescricoes: um evento por transicao realmente persistida (nao por linha).
    if "prescricao" in allowed:
        for field, tipo, situ in PRESCRICAO_TRANSICOES:
            if situacao is not None and situacao != situ:
                continue
            col = getattr(m.Prescricao, field)
            q = select(m.Prescricao).where(
                m.Prescricao.ilpi_id == tenant,
                m.Prescricao.residente_id == residente_id,
                m.Prescricao.situacao != "rascunho",
                col.isnot(None),
            )
            if desde is not None:
                q = q.where(col >= _utc(desde))
            if ate is not None:
                q = q.where(col <= _utc(ate))
            q = _apply_keyset(q, col, col, m.Prescricao.id, "prescricao", tipo, cursor_tuple, limit)
            rows = (await db.execute(q)).scalars().all()
            # #387 (E2.7, D57): resumo com o nome do medicamento, nao o codigo.
            med_ids = {r.medicamento_id for r in rows}
            med_nomes = dict((await db.execute(select(m.Medicamento.id, m.Medicamento.nome).where(
                m.Medicamento.id.in_(med_ids), m.Medicamento.ilpi_id == tenant))).all()) if med_ids else {}
            for r in rows:
                stamp = _utc(getattr(r, field))
                events.append(_event(
                    ocorrido_em=stamp,
                    registrado_em=stamp,
                    origem="prescricao",
                    tipo=tipo,
                    categoria=ORIGEM_CATEGORIA["prescricao"],
                    registro_id=r.id,
                    residente_id=residente_id,
                    autor_id=r.autor_id,
                    resumo=f"Prescrição {_rotulo(situ)}: {med_nomes.get(r.medicamento_id) or (r.medicamento_snapshot or {}).get('nome') or 'medicamento'}",
                    situacao=situ,
                    substituido=situ == "substituida",
                ))

    # Administracoes
    if "administracao" in allowed:
        q = select(m.Administracao).where(m.Administracao.ilpi_id == tenant, m.Administracao.residente_id == residente_id)
        if desde is not None:
            q = q.where(m.Administracao.ocorrido_em >= _utc(desde))
        if ate is not None:
            q = q.where(m.Administracao.ocorrido_em <= _utc(ate))
        if situacao is not None:
            q = q.where(m.Administracao.resultado == situacao)
        q = _apply_keyset(q, m.Administracao.ocorrido_em, m.Administracao.registrado_em, m.Administracao.id, "administracao", "administracao", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        ids = [r.id for r in rows]
        substituido_por_map: dict[str, str] = {}
        if ids:
            succ = (await db.execute(
                select(m.Administracao.id, m.Administracao.substitui_id).where(
                    m.Administracao.ilpi_id == tenant,
                    m.Administracao.residente_id == residente_id,
                    m.Administracao.substitui_id.in_(ids),
                )
            )).all()
            substituido_por_map = {s.substitui_id: s.id for s in succ}
        fuso = await fuso_da_ilpi(db, tenant)
        doses = {d.id: d for d in (await db.scalars(select(m.DosePrevista).where(
            m.DosePrevista.ilpi_id == tenant, m.DosePrevista.id.in_({r.dose_prevista_id for r in rows})))).all()} if rows else {}
        prescricoes = {p.id: p for p in (await db.scalars(select(m.Prescricao).where(
            m.Prescricao.ilpi_id == tenant, m.Prescricao.id.in_({r.prescricao_id for r in rows})))).all()} if rows else {}
        for r in rows:
            dose = doses.get(r.dose_prevista_id)
            events.append(_event(
                ocorrido_em=_utc(r.ocorrido_em),
                registrado_em=_utc(r.registrado_em),
                origem="administracao",
                tipo="administracao",
                categoria=ORIGEM_CATEGORIA["administracao"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.executor_id,
                resumo=resumo_administracao(prescricoes.get(r.prescricao_id), r, dose.previsto_em if dose else None, fuso),
                situacao=r.resultado,
                estornado=r.estornado_em is not None,
                motivo_estorno=r.motivo_estorno,
                substituto=r.substitui_id is not None,
                substitui_id=r.substitui_id,
                substituido=r.id in substituido_por_map,
                substituido_por=substituido_por_map.get(r.id),
            ))

    # PAIS (estado efetivo atual por versao; historico ja fica em linhas separadas)
    if "pais" in allowed:
        q = select(m.PlanoCuidados).where(m.PlanoCuidados.ilpi_id == tenant, m.PlanoCuidados.residente_id == residente_id, m.PlanoCuidados.situacao.in_(EFFECTIVE_PAIS_STATES))
        if situacao is not None:
            q = q.where(m.PlanoCuidados.situacao == situacao)

        def _pais_ocorr(r):
            if r.situacao in ("aprovado", "vigente"):
                return _utc(r.aprovado_em) or _utc(r.created_at)
            if r.situacao == "encerrado":
                return _utc(r.encerrado_em) or _utc(r.aprovado_em) or _utc(r.created_at)
            return _utc(r.created_at)

        # keyset SQL usa a mesma expressao de timestamp que ocorrido_em do evento,
        # garantindo que o cursor seja comparavel ao valor real exibido ao cliente.
        _pais_ocorr_col = case(
            (m.PlanoCuidados.situacao.in_(["aprovado", "vigente"]),
             func.coalesce(m.PlanoCuidados.aprovado_em, m.PlanoCuidados.created_at)),
            (m.PlanoCuidados.situacao == "encerrado",
             func.coalesce(m.PlanoCuidados.encerrado_em, m.PlanoCuidados.aprovado_em, m.PlanoCuidados.created_at)),
            else_=m.PlanoCuidados.created_at,
        )
        q = _apply_keyset(q, _pais_ocorr_col, m.PlanoCuidados.created_at, m.PlanoCuidados.id, "pais", "pais", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        for r in rows:
            ocorr = _pais_ocorr(r)
            if desde is not None and ocorr and ocorr < _utc(desde):
                continue
            if ate is not None and ocorr and ocorr > _utc(ate):
                continue
            events.append(_event(
                ocorrido_em=ocorr,
                registrado_em=_utc(r.created_at) or ocorr,
                origem="pais",
                tipo="pais",
                categoria=ORIGEM_CATEGORIA["pais"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.autor_id,
                resumo=_resumo_pais(r),
                situacao=r.situacao,
                link=f"/plano/{r.id}",
                substituido=r.situacao == "substituido",
                substituido_por=r.superseded_by,
            ))

    # Execucoes cuidado
    if "execucao_cuidado" in allowed:
        q = select(m.ExecucaoCuidado).where(m.ExecucaoCuidado.ilpi_id == tenant, m.ExecucaoCuidado.residente_id == residente_id)
        if desde is not None:
            q = q.where(m.ExecucaoCuidado.ocorrido_em >= _utc(desde))
        if ate is not None:
            q = q.where(m.ExecucaoCuidado.ocorrido_em <= _utc(ate))
        if situacao is not None:
            q = q.where(m.ExecucaoCuidado.resultado == situacao)
        q = _apply_keyset(q, m.ExecucaoCuidado.ocorrido_em, m.ExecucaoCuidado.registrado_em, m.ExecucaoCuidado.id, "execucao_cuidado", "execucao_cuidado", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        ids = [r.id for r in rows]
        substituido_por_map = {}
        if ids:
            succ = (await db.execute(
                select(m.ExecucaoCuidado.id, m.ExecucaoCuidado.substitui_id).where(
                    m.ExecucaoCuidado.ilpi_id == tenant,
                    m.ExecucaoCuidado.residente_id == residente_id,
                    m.ExecucaoCuidado.substitui_id.in_(ids),
                )
            )).all()
            substituido_por_map = {s.substitui_id: s.id for s in succ}
        fuso = await fuso_da_ilpi(db, tenant)
        ocorrencias = {o.id: o for o in (await db.scalars(select(m.OcorrenciaCuidado).where(
            m.OcorrenciaCuidado.ilpi_id == tenant, m.OcorrenciaCuidado.id.in_({r.ocorrencia_id for r in rows})))).all()} if rows else {}
        intervencoes = dict((await db.execute(select(m.PaisIntervencao.id, m.PaisIntervencao.descricao).where(
            m.PaisIntervencao.ilpi_id == tenant,
            m.PaisIntervencao.id.in_({o.intervencao_id for o in ocorrencias.values()})))).all()) if ocorrencias else {}
        for r in rows:
            oc = ocorrencias.get(r.ocorrencia_id)
            events.append(_event(
                ocorrido_em=_utc(r.ocorrido_em),
                registrado_em=_utc(r.registrado_em),
                origem="execucao_cuidado",
                tipo="execucao_cuidado",
                categoria=ORIGEM_CATEGORIA["execucao_cuidado"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.executor_id,
                resumo=resumo_execucao(intervencoes.get(oc.intervencao_id) if oc else None, r,
                                       oc.previsto_em if oc else None, fuso),
                situacao=r.resultado,
                estornado=r.estornado_em is not None,
                motivo_estorno=r.motivo_estorno,
                substituto=r.substitui_id is not None,
                substitui_id=r.substitui_id,
                substituido=r.id in substituido_por_map,
                substituido_por=substituido_por_map.get(r.id),
            ))

    # Ocupacao
    if "ocupacao" in allowed:
        q = select(m.OcupacaoHistorico).where(m.OcupacaoHistorico.instituicao_id == tenant, m.OcupacaoHistorico.residente_id == residente_id)
        if desde is not None:
            q = q.where(m.OcupacaoHistorico.data_entrada >= _utc(desde))
        if ate is not None:
            q = q.where(m.OcupacaoHistorico.data_entrada <= _utc(ate))
        if situacao is not None:
            q = q.where(m.OcupacaoHistorico.tipo_movimentacao == situacao)
        q = _apply_keyset(q, m.OcupacaoHistorico.data_entrada, m.OcupacaoHistorico.created_at, m.OcupacaoHistorico.id, "ocupacao", "ocupacao", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        for r in rows:
            events.append(_event(
                ocorrido_em=_utc(r.data_entrada),
                registrado_em=_utc(r.created_at) or _utc(r.data_entrada),
                origem="ocupacao",
                tipo="ocupacao",
                categoria=ORIGEM_CATEGORIA["ocupacao"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.usuario_id,
                resumo=f"Leito: {_rotulo(r.tipo_movimentacao)}",
                situacao=r.tipo_movimentacao,
            ))

    # Ausencias
    if "ausencia" in allowed:
        q = select(m.Ausencia).where(m.Ausencia.instituicao_id == tenant, m.Ausencia.residente_id == residente_id)
        if desde is not None:
            q = q.where(m.Ausencia.data_inicio >= _utc(desde))
        if ate is not None:
            q = q.where(m.Ausencia.data_inicio <= _utc(ate))
        if situacao is not None:
            if situacao not in ("hospitalizacao", "saida_temporaria", "ativa", "encerrada"):
                q = q.where(m.Ausencia.id == "__none__")
            elif situacao in ("hospitalizacao", "saida_temporaria"):
                q = q.where(m.Ausencia.tipo == situacao)
            elif situacao == "ativa":
                q = q.where(m.Ausencia.data_fim.is_(None))
            elif situacao == "encerrada":
                q = q.where(m.Ausencia.data_fim.isnot(None))
        q = _apply_keyset(q, m.Ausencia.data_inicio, m.Ausencia.created_at, m.Ausencia.id, "ausencia", "ausencia", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        for r in rows:
            events.append(_event(
                ocorrido_em=_utc(r.data_inicio),
                registrado_em=_utc(r.created_at) or _utc(r.data_inicio),
                origem="ausencia",
                tipo="ausencia",
                categoria=ORIGEM_CATEGORIA["ausencia"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.usuario_id,
                resumo=f"Ausência: {_rotulo(r.tipo)}",
                situacao=r.tipo,
            ))

    # Saida do residente (N2): estorno fica visivel no proprio evento.
    if "saida" in allowed:
        q = select(m.ResidenteSaida).where(m.ResidenteSaida.ilpi_id == tenant, m.ResidenteSaida.residente_id == residente_id)
        if desde is not None:
            q = q.where(m.ResidenteSaida.ocorrido_em >= _utc(desde))
        if ate is not None:
            q = q.where(m.ResidenteSaida.ocorrido_em <= _utc(ate))
        if situacao is not None:
            q = q.where(m.ResidenteSaida.tipo == situacao)
        q = _apply_keyset(q, m.ResidenteSaida.ocorrido_em, m.ResidenteSaida.registrado_em, m.ResidenteSaida.id, "saida", "saida", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        for r in rows:
            events.append(_event(
                ocorrido_em=_utc(r.ocorrido_em),
                registrado_em=_utc(r.registrado_em),
                origem="saida",
                tipo="saida",
                categoria=ORIGEM_CATEGORIA["saida"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.registrado_por,
                resumo=f"Saída do residente: {_rotulo(r.tipo)}",
                situacao=r.tipo,
                estornado=r.estornado_em is not None,
                motivo_estorno=r.motivo_estorno,
            ))

    # S6.3 (#465): fechamento do balanço hídrico, no fim do período; estornado continua visível.
    if "balanco_hidrico" in allowed:
        f_ = m.BalancoHidricoFechamento
        q = select(f_).where(f_.ilpi_id == tenant, f_.residente_id == residente_id)
        if desde is not None:
            q = q.where(f_.periodo_fim >= _utc(desde))
        if ate is not None:
            q = q.where(f_.periodo_fim <= _utc(ate))
        if situacao is not None:
            q = q.where(f_.estornado_em.is_(None) if situacao == "fechado" else f_.estornado_em.is_not(None))
        q = _apply_keyset(q, f_.periodo_fim, f_.fechado_em, f_.id, "balanco_hidrico", "fechamento", cursor_tuple, limit)
        rows = (await db.execute(q)).scalars().all()
        for r in rows:
            sem_medida = f", {r.saidas_sem_medida} saída(s) sem medida" if r.saidas_sem_medida else ""
            events.append(_event(
                ocorrido_em=_utc(r.periodo_fim),
                registrado_em=_utc(r.fechado_em),
                origem="balanco_hidrico",
                tipo="fechamento",
                categoria=ORIGEM_CATEGORIA["balanco_hidrico"],
                registro_id=r.id,
                residente_id=residente_id,
                autor_id=r.fechado_por,
                resumo=(f"Balanço hídrico fechado: entrada {r.total_entrada_ml} mL, saída {r.total_saida_ml} mL, "
                        f"saldo {r.saldo_ml:+d} mL{sem_medida}"),
                situacao="estornado" if r.estornado_em is not None else "fechado",
                estornado=r.estornado_em is not None,
                motivo_estorno=r.motivo_estorno,
            ))

    # filtro categoria residual (defesa extra; allowed ja restringe por origem)
    if categoria is not None:
        events = [e for e in events if e["categoria"] == categoria]

    # ordenacao global estavel DESC pela 5-tupla (ocorrido_em, registrado_em, origem, registro_id, tipo)
    def sort_key(e):
        return (
            e["ocorrido_em"] or datetime.min.replace(tzinfo=timezone.utc),
            e["registrado_em"] or datetime.min.replace(tzinfo=timezone.utc),
            e["origem"],
            e["registro_id"],
            e["tipo"],
        )

    events.sort(key=sort_key, reverse=True)

    # deduplicacao defesa: garante chave unica (origem, registro_id, tipo)
    seen = set()
    deduped = []
    for e in events:
        key = (e["origem"], e["registro_id"], e["tipo"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(e)
    events = deduped

    has_more = len(events) > limit
    page = events[:limit]
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = _encode_cursor(last["ocorrido_em"], last["registrado_em"] or last["ocorrido_em"], last["origem"], last["registro_id"], last["tipo"])

    # N1: nome do autor resolvido no servidor, so para os ids da pagina (linhas
    # ja filtradas pelo tenant). Sem FK, vale o nome em texto gravado na origem.
    autor_ids = {e["autor_id"] for e in page if e["autor_id"]}
    nomes = dict((await db.execute(select(m.User.id, m.User.nome).where(m.User.id.in_(autor_ids)))).all()) if autor_ids else {}
    for e in page:
        texto = e.pop("autor_texto")
        e["autor_nome"] = nomes.get(e["autor_id"]) or texto

    items = [ProntuarioEvento(**e) for e in page]
    # #339 (D3): uma linha de auditoria por abertura do prontuario (primeira pagina).
    # Paginas seguintes (com cursor) sao a mesma leitura. Sem valores clinicos.
    if cursor is None:
        add_audit(db, acao="prontuario.acesso", entidade="residentes", registro_id=residente.id,
                  usuario_id=context.user.id, ilpi_id=context.ilpi_id,
                  valores_posteriores={"origens": sorted(allowed)}, request=request)
        await db.commit()
    return ProntuarioResponse(items=items, next_cursor=next_cursor, has_more=has_more)
