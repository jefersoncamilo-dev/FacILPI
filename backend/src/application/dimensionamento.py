"""#362 (Sprint 3, Issue B): dimensionamento da equipe por grau de dependencia e turno.

Responde, para cada turno, se a escala planejada cobre a equipe minima pedida
pela regra da ILPI. Avisa; nunca bloqueia a escala.

- Regra (D2): ``regras_dimensionamento``, uma versao ativa por ILPI, gravada so
  com ``dimensionamento:gerenciar`` (RT). Nenhum valor da RDC 502 no codigo: os
  numeros, as categorias que contam e o arredondamento sao validados pelo RT
  contra o texto vigente. Sem regra, "nao configurado" e nenhum alerta.
- Residentes (D3/D4): situacao ``Ativo`` com grau ``ativo`` de
  ``graus_dependencia`` (sempre confirmado por pessoa). Grau vencido conta e e
  informado. Sem grau: fora da conta, informado, e o resultado fica ``parcial``.
  Nada e inferido (nem Katz, nem "assumir Grau III").
- Escalados (D5/D6): escala ``prevista`` do turno que cruza o periodo do turno
  na data, um por funcionario, cuja categoria (``funcionario_categorias``) esta
  no requisito. Sem categoria e escala sem turno nao contam e sao informados.
  Pos-QA E5.5 (D60): no turno em curso, quem esta de plantao (``em_andamento``,
  no turno ou sem turno) tambem conta como escalado, uma vez por funcionario,
  pela mesma categoria; ``presentes`` segue informando o plantao real.
- Necessario: ``max(minimo, ceil(soma(n_grau / residentes_por_profissional)))``
  por requisito e turno, com fracao exata (um unico arredondamento).

- Categoria do funcionario (D5): ``GET/PUT /dimensionamento/categorias``, com
  ``funcionarios:ler``/``funcionarios:atualizar``; autor da sessao, auditada.

O GET do dimensionamento nao grava nada. Tenant da sessao.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from fractions import Fraction
from math import ceil
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from . import schemas as s
from .alertas import RESIDENTE_ATIVO, _fuso
from .audit import add_audit
from .security import SecurityContext, require_permission

dimensionamento_router = APIRouter(prefix="/dimensionamento", tags=["dimensionamento"])
escala_dimensionamento_router = APIRouter(prefix="/escala", tags=["escala"])

DIMENSIONAMENTO_TURNO_INVALIDO = "DIMENSIONAMENTO_TURNO_INVALIDO"
DIMENSIONAMENTO_CONFLITO = "DIMENSIONAMENTO_CONFLITO"


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(valor: Optional[datetime]) -> Optional[datetime]:
    if valor is None:
        return None
    return valor.replace(tzinfo=timezone.utc) if valor.tzinfo is None else valor.astimezone(timezone.utc)


def janela_do_turno(turno: m.Turno, dia: date, fuso: ZoneInfo) -> tuple[datetime, datetime]:
    """Periodo do turno que comeca no dia (fuso da ILPI); fim <= inicio atravessa a meia-noite."""
    hi, mi = (int(x) for x in turno.hora_inicio.split(":"))
    hf, mf = (int(x) for x in turno.hora_fim.split(":"))
    fim_dia = dia + timedelta(days=1) if (hf, mf) <= (hi, mi) else dia
    inicio = datetime.combine(dia, time(hi, mi), tzinfo=fuso).astimezone(timezone.utc)
    fim = datetime.combine(fim_dia, time(hf, mf), tzinfo=fuso).astimezone(timezone.utc)
    return inicio, fim


def necessario(requisito: dict, por_grau: dict[str, int]) -> int:
    carga = sum((Fraction(por_grau.get(g, 0), requisito["residentes_por_profissional"][g]) for g in s.GRAUS_OFICIAIS),
                Fraction(0))
    return max(int(requisito.get("minimo", 1)), ceil(carga))


async def regra_ativa(db: AsyncSession, ilpi: str) -> Optional[m.RegraDimensionamento]:
    return (await db.scalars(select(m.RegraDimensionamento).where(
        m.RegraDimensionamento.ilpi_id == ilpi, m.RegraDimensionamento.situacao == "ativa"))).first()


@dataclass
class _Residentes:
    ativos: int
    por_grau: dict[str, int]
    sem_grau: int
    graus_vencidos: int


async def _residentes(db: AsyncSession, ilpi: str, hoje: date) -> _Residentes:
    ativos = (await db.scalars(select(m.Residente.id).where(
        m.Residente.instituicao_id == ilpi, m.Residente.situacao == RESIDENTE_ATIVO))).all()
    graus = {r.residente_id: r for r in (await db.execute(
        select(m.GrauDependencia.residente_id, m.GrauDependencia.classificacao, m.GrauDependencia.validade)
        .where(m.GrauDependencia.ilpi_id == ilpi, m.GrauDependencia.situacao == "ativo"))).all()}
    por_grau = {g: 0 for g in s.GRAUS_OFICIAIS}
    sem_grau = vencidos = 0
    for rid in ativos:
        grau = graus.get(rid)
        if grau is None or grau.classificacao not in por_grau:
            sem_grau += 1
            continue
        por_grau[grau.classificacao] += 1
        if grau.validade is not None and grau.validade < hoje:
            vencidos += 1
    return _Residentes(len(ativos), por_grau, sem_grau, vencidos)


async def calcular(db: AsyncSession, ilpi: str, dia: date, *, fuso: ZoneInfo, agora: datetime,
                   regra: Optional[m.RegraDimensionamento] = None) -> s.DimensionamentoResposta:
    """Necessario x escalado para cada requisito e turno que comeca em ``dia``. Nada e gravado."""
    regra = regra or await regra_ativa(db, ilpi)
    if regra is None:
        return s.DimensionamentoResposta(data=dia, fuso=fuso.key, configurado=False, gerado_em=agora)

    requisitos = regra.regra.get("requisitos", [])
    hoje = agora.astimezone(fuso).date()
    residentes = await _residentes(db, ilpi, hoje)
    turno_ids = {t for r in requisitos for t in r["turno_ids"]}
    turnos = {t.id: t for t in (await db.scalars(select(m.Turno).where(
        m.Turno.ilpi_id == ilpi, m.Turno.id.in_(turno_ids)))).all()} if turno_ids else {}
    ativos = {tid: t for tid, t in turnos.items() if t.situacao == "ativo"}
    janelas = {tid: janela_do_turno(t, dia, fuso) for tid, t in ativos.items()}

    inicio_dia = datetime.combine(dia, time.min, tzinfo=fuso).astimezone(timezone.utc)
    fim_busca = max([inicio_dia + timedelta(days=1)] + [f for _, f in janelas.values()])
    escalas = (await db.execute(
        select(m.Escala.funcionario_id, m.Escala.turno_id, m.Escala.inicio_previsto, m.Escala.fim_previsto,
               m.FuncionarioCategoria.categoria)
        .join(m.Funcionario, (m.Funcionario.id == m.Escala.funcionario_id) & (m.Funcionario.ilpi_id == m.Escala.ilpi_id))
        .outerjoin(m.FuncionarioCategoria, (m.FuncionarioCategoria.funcionario_id == m.Funcionario.id)
                   & (m.FuncionarioCategoria.ilpi_id == m.Funcionario.ilpi_id))
        .where(m.Escala.ilpi_id == ilpi, m.Escala.situacao == "prevista",
               m.Escala.inicio_previsto < fim_busca, m.Escala.fim_previsto > inicio_dia))).all()
    fim_dia = inicio_dia + timedelta(days=1)
    sem_turno = sum(1 for e in escalas if e.turno_id is None
                    and _utc(e.inicio_previsto) < fim_dia and _utc(e.fim_previsto) > inicio_dia)

    itens: list[s.DimensionamentoItem] = []
    for indice, req in enumerate(requisitos):
        precisa = necessario(req, residentes.por_grau)
        for tid in req["turno_ids"]:
            if tid not in ativos:
                continue
            inicio, fim = janelas[tid]
            no_turno: dict[str, Optional[str]] = {}
            for e in escalas:
                if e.turno_id == tid and _utc(e.inicio_previsto) < fim and _utc(e.fim_previsto) > inicio:
                    no_turno[e.funcionario_id] = e.categoria
            presentes = None
            if inicio <= agora < fim:
                presentes = (await db.execute(select(func.count(func.distinct(m.Plantao.funcionario_id))).where(
                    m.Plantao.ilpi_id == ilpi, m.Plantao.turno_id == tid, m.Plantao.situacao == "em_andamento"))
                ).scalar_one()
                # E5.5 (D60): quem está de plantão agora conta como escalado, mesmo sem escala prevista.
                for fid, categoria in await _de_plantao(db, ilpi, tid):
                    no_turno.setdefault(fid, categoria)
            escalados = sum(1 for c in no_turno.values() if c in req["categorias"])
            itens.append(s.DimensionamentoItem(
                requisito=req["nome"], requisito_indice=indice, categorias=list(req["categorias"]),
                turno_id=tid, turno_nome=ativos[tid].nome, inicio=inicio, fim=fim, necessario=precisa,
                escalados=escalados, sem_categoria=sum(1 for c in no_turno.values() if c is None),
                faltam=max(0, precisa - escalados),
                situacao="insuficiente" if escalados < precisa else "suficiente", presentes=presentes))
    itens.sort(key=lambda i: (i.inicio, i.turno_nome, i.requisito_indice))
    return s.DimensionamentoResposta(
        data=dia, fuso=fuso.key, configurado=True, regra_versao=regra.versao,
        referencia_normativa=regra.referencia_normativa, parcial=residentes.sem_grau > 0,
        residentes=s.DimensionamentoResidentes(ativos=residentes.ativos, por_grau=residentes.por_grau,
                                              sem_grau=residentes.sem_grau, graus_vencidos=residentes.graus_vencidos),
        itens=itens, escalas_sem_turno=sem_turno,
        turnos_inativos=len({t for r in requisitos for t in r["turno_ids"]} - set(ativos)), gerado_em=agora)


async def _de_plantao(db: AsyncSession, ilpi: str, turno_id: str) -> list[tuple[str, Optional[str]]]:
    """Funcionários com plantão em andamento neste turno ou sem turno, com a categoria (nula se não tiver)."""
    return (await db.execute(
        select(m.Plantao.funcionario_id, m.FuncionarioCategoria.categoria).distinct()
        .outerjoin(m.FuncionarioCategoria, (m.FuncionarioCategoria.funcionario_id == m.Plantao.funcionario_id)
                   & (m.FuncionarioCategoria.ilpi_id == m.Plantao.ilpi_id))
        .where(m.Plantao.ilpi_id == ilpi, m.Plantao.situacao == "em_andamento",
               (m.Plantao.turno_id == turno_id) | m.Plantao.turno_id.is_(None)))).all()


async def fim_do_turno_do_alerta(db: AsyncSession, ilpi: str, alerta_id: str) -> Optional[datetime]:
    """Fim do turno de um id ``escala_insuficiente:<data>:<turno_id>:<indice>`` (None se nao der para saber)."""
    partes = alerta_id.split(":")
    if len(partes) != 4:
        return None
    try:
        dia = date.fromisoformat(partes[1])
    except ValueError:
        return None
    turno = (await db.scalars(select(m.Turno).where(m.Turno.ilpi_id == ilpi, m.Turno.id == partes[2]))).first()
    if turno is None:
        return None
    return janela_do_turno(turno, dia, await _fuso(db, ilpi))[1]


@escala_dimensionamento_router.get("/dimensionamento", response_model=s.DimensionamentoResposta)
async def dimensionamento_do_dia(
    data: Optional[date] = Query(None, description="Dia (fuso da ILPI); padrao: hoje"),
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("dimensionamento:ler")),
):
    fuso = await _fuso(db, context.ilpi_id)
    agora = _agora()
    return await calcular(db, context.ilpi_id, data or agora.astimezone(fuso).date(), fuso=fuso, agora=agora)


async def _resposta_regras(db: AsyncSession, regras: list[m.RegraDimensionamento]) -> list[s.RegraDimensionamentoResposta]:
    autores = {r.criado_por for r in regras}
    nomes = dict((await db.execute(select(m.User.id, m.User.nome).where(m.User.id.in_(autores)))).all()) if autores else {}
    return [s.RegraDimensionamentoResposta(
        id=r.id, versao=r.versao, situacao=r.situacao, requisitos=r.regra.get("requisitos", []),
        referencia_normativa=r.referencia_normativa, justificativa=r.justificativa, criado_por=r.criado_por,
        criado_por_nome=nomes.get(r.criado_por), created_at=_utc(r.created_at), substituida_em=_utc(r.substituida_em),
    ) for r in regras]


@dimensionamento_router.get("/regras", response_model=list[s.RegraDimensionamentoResposta])
async def listar_regras(
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("dimensionamento:ler")),
):
    """Todas as versoes da ILPI, da mais nova para a mais antiga."""
    regras = (await db.scalars(select(m.RegraDimensionamento).where(
        m.RegraDimensionamento.ilpi_id == context.ilpi_id).order_by(m.RegraDimensionamento.versao.desc()))).all()
    return await _resposta_regras(db, list(regras))


@dimensionamento_router.post("/regras", response_model=s.RegraDimensionamentoResposta, status_code=201)
async def gravar_regra(
    payload: s.RegraDimensionamentoCriar,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("dimensionamento:gerenciar")),
):
    """Nova versao da regra; a ativa anterior fica ``substituida``. Autor da sessao."""
    ilpi = context.ilpi_id
    turno_ids = {t for r in payload.requisitos for t in r.turno_ids}
    existentes = set((await db.scalars(select(m.Turno.id).where(
        m.Turno.ilpi_id == ilpi, m.Turno.id.in_(turno_ids)))).all())
    if existentes != turno_ids:
        # Mesmo texto para turno inexistente e de outra ILPI: nao revela existencia.
        raise HTTPException(status_code=422, detail={"code": DIMENSIONAMENTO_TURNO_INVALIDO,
                                                     "message": "Turno não encontrado nesta ILPI"})
    anterior = (await db.scalars(select(m.RegraDimensionamento).where(
        m.RegraDimensionamento.ilpi_id == ilpi, m.RegraDimensionamento.situacao == "ativa").with_for_update())).first()
    ultima = (await db.execute(select(func.max(m.RegraDimensionamento.versao)).where(
        m.RegraDimensionamento.ilpi_id == ilpi))).scalar_one()
    agora = _agora()
    if anterior is not None:
        anterior.situacao, anterior.substituida_em = "substituida", agora
        await db.flush()
    nova = m.RegraDimensionamento(
        ilpi_id=ilpi, versao=(ultima or 0) + 1, situacao="ativa",
        regra={"requisitos": [r.model_dump() for r in payload.requisitos]},
        referencia_normativa=payload.referencia_normativa, justificativa=payload.justificativa,
        criado_por=context.user.id)
    db.add(nova)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail={"code": DIMENSIONAMENTO_CONFLITO,
                                                     "message": "Outra versão da regra foi gravada agora; recarregue"})
    add_audit(db, acao="dimensionamento.regra_gravada", entidade="regras_dimensionamento", registro_id=nova.id,
              usuario_id=context.user.id, ilpi_id=ilpi,
              valores_anteriores={"versao": anterior.versao, "id": anterior.id} if anterior is not None else None,
              valores_posteriores={"versao": nova.versao, "regra": nova.regra,
                                   "referencia_normativa": nova.referencia_normativa,
                                   "justificativa": nova.justificativa},
              request=request)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail={"code": DIMENSIONAMENTO_CONFLITO,
                                                     "message": "Outra versão da regra foi gravada agora; recarregue"})
    await db.refresh(nova)
    return (await _resposta_regras(db, [nova]))[0]


# ---- Categoria assistencial do funcionario (D5) ----

def _categoria_resposta(func_: m.Funcionario, cat: Optional[m.FuncionarioCategoria]) -> s.CategoriaFuncionarioResposta:
    return s.CategoriaFuncionarioResposta(
        funcionario_id=func_.id, funcionario_nome=func_.nome, situacao=func_.situacao,
        categoria=cat.categoria if cat else None, atualizado_por=cat.atualizado_por if cat else None,
        atualizado_em=_utc(cat.atualizado_em) if cat else None)


@dimensionamento_router.get("/categorias", response_model=list[s.CategoriaFuncionarioResposta])
async def listar_categorias(
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:ler")),
):
    """Funcionarios da ILPI com a categoria assistencial (nula quando nao definida)."""
    linhas = (await db.execute(
        select(m.Funcionario, m.FuncionarioCategoria)
        .outerjoin(m.FuncionarioCategoria, (m.FuncionarioCategoria.funcionario_id == m.Funcionario.id)
                   & (m.FuncionarioCategoria.ilpi_id == m.Funcionario.ilpi_id))
        .where(m.Funcionario.ilpi_id == context.ilpi_id).order_by(m.Funcionario.nome))).all()
    return [_categoria_resposta(f, c) for f, c in linhas]


@dimensionamento_router.put("/categorias/{funcionario_id}", response_model=s.CategoriaFuncionarioResposta)
async def definir_categoria(
    funcionario_id: str,
    payload: s.CategoriaFuncionarioDefinir,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:atualizar")),
):
    """Define (ou limpa, com nulo) a categoria. Descreve; nao concede permissao."""
    ilpi = context.ilpi_id
    func_ = (await db.scalars(select(m.Funcionario).where(
        m.Funcionario.id == funcionario_id, m.Funcionario.ilpi_id == ilpi))).first()
    if func_ is None:
        raise HTTPException(status_code=404, detail="Funcionário não encontrado")
    atual = await db.get(m.FuncionarioCategoria, funcionario_id)
    antes = atual.categoria if atual else None
    if antes == payload.categoria:
        return _categoria_resposta(func_, atual)
    if payload.categoria is None:
        await db.delete(atual)
        atual = None
    elif atual is None:
        atual = m.FuncionarioCategoria(funcionario_id=func_.id, ilpi_id=ilpi, categoria=payload.categoria,
                                       atualizado_por=context.user.id, atualizado_em=_agora())
        db.add(atual)
    else:
        atual.categoria, atual.atualizado_por, atual.atualizado_em = payload.categoria, context.user.id, _agora()
    add_audit(db, acao="funcionario.categoria_assistencial", entidade="funcionarios", registro_id=func_.id,
              usuario_id=context.user.id, ilpi_id=ilpi,
              valores_anteriores={"categoria_assistencial": antes},
              valores_posteriores={"categoria_assistencial": payload.categoria}, request=request)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail={"code": DIMENSIONAMENTO_CONFLITO,
                                                     "message": "A categoria foi alterada agora; recarregue"})
    if atual is not None:
        await db.refresh(atual)
    return _categoria_resposta(func_, atual)
