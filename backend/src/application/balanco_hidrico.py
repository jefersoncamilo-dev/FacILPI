"""Sprint 6 (S6.3, #465): balanço hídrico de 24 h, fechado pela Enfermagem ou pelo RT.

- Registro de entrada ou saída em mL (``balanco_hidrico_registros``), append-only:
  corrigir é estornar, com substituto opcional. A saída que não dá para medir
  (fralda sem pesagem) entra como ``sem_medida``, sem volume: o sistema não estima
  mL e a consolidação avisa que o saldo é parcial (D9).
- Período de 24 h corridas a partir da hora de início da ILPI
  (``parametros_ilpi.balanco_hidrico_hora_inicio``, padrão 07:00, D5), no fuso da
  ILPI. Subtotais por turno (``TURNOS`` da rotina) são só informativos.
- Fechamento (``balanco_hidrico_fechamentos``) só depois do fim do período, com a
  foto dos totais. Período fechado não recebe nem perde registro (409); para
  corrigir, estorna-se o fechamento com motivo, corrige-se e fecha-se de novo (D11).
- Medidas rápidas (decisão do PO de 18/12): a ILPI configura medidas com volume em mL
  (ex.: copo 200 mL, xícara 150 mL) em ``parametros_ilpi.balanco_hidrico_medidas``.
  O registro informa a medida OU o mL; com a medida, o servidor grava o volume
  configurado e o nome da medida (foto do ato: mudar a medida depois não altera o
  que foi registrado).
- Nenhuma faixa, meta ou alerta (D12): o sistema informa, o profissional decide.

Tenant, autor e quem fecha vêm da sessão; 404 cross-tenant; toda mutação auditada.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .audit import add_audit
from .saida_residente import SITUACOES_SAIDA
from .security import RESOURCE_NOT_FOUND, SecurityContext, require_ilpi_context, require_permission
from .tempo import fuso_da_ilpi

balanco_router = APIRouter(prefix="/balanco-hidrico", tags=["balanco-hidrico"], dependencies=[Depends(require_ilpi_context)])

BALANCO_CONFLITO = "BALANCO_CONFLITO"
BALANCO_INVALIDO = "BALANCO_INVALIDO"
HORA_INICIO_PADRAO = 7
VIAS = {
    "entrada": ("oral", "enteral", "parenteral", "outra"),
    "saida": ("diurese", "evacuacao", "vomito", "drenagem", "outra"),
}
# D10: trava de digitação, não faixa clínica.
VOLUME_MAXIMO_ML = 5000
# Registro atrasado: até 24 h para trás (padrão G7 do registro de cuidado).
JANELA_ATRASO = timedelta(hours=24)
# Mesmos turnos do mapa da rotina (rotina.TURNOS): manhã 7–13, tarde 13–19, noite 19–7.
TURNOS = (("manha", 7, 13), ("tarde", 13, 19))
MEDIDAS_MAXIMO = 12


# ---- contratos ----

class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MedidaRapida(_Entrada):
    """Medida configurada pela ILPI (ex.: copo, 200 mL). Volume dentro da trava D10."""
    nome: str = Field(min_length=1, max_length=40)
    volume_ml: int = Field(ge=1, le=VOLUME_MAXIMO_ML)


def validar_medidas(medidas: Optional[list]) -> Optional[list]:
    if medidas is None:
        return None
    vistos = set()
    for medida in medidas:
        chave = medida.nome.casefold()
        if chave in vistos:
            raise ValueError(f"Medida repetida: {medida.nome}")
        vistos.add(chave)
    return medidas


class RegistroCreate(_Entrada):
    residente_id: str
    tipo: Literal["entrada", "saida"]
    via: str
    volume_ml: Optional[int] = None
    # Nome de uma medida rápida da ILPI; o servidor põe o volume configurado.
    medida: Optional[str] = Field(None, min_length=1, max_length=40)
    sem_medida: bool = False
    ocorrido_em: AwareDatetime
    observacao: Optional[str] = Field(None, max_length=1000)

    @model_validator(mode="after")
    def coerente(self):
        if self.via not in VIAS[self.tipo]:
            raise ValueError(f"Escolha a via da lista: {', '.join(VIAS[self.tipo])}")
        if self.sem_medida:
            if self.tipo != "saida":
                raise ValueError("Só a saída pode ser registrada sem medida")
            if self.volume_ml is not None or self.medida is not None:
                raise ValueError("Sem medida não leva volume")
        elif self.medida is not None:
            if self.volume_ml is not None:
                raise ValueError("Escolha a medida ou informe o volume em mL, não os dois")
        elif self.volume_ml is None or not 1 <= self.volume_ml <= VOLUME_MAXIMO_ML:
            raise ValueError(f"Informe o volume em mL, de 1 a {VOLUME_MAXIMO_ML}")
        return self


class RegistroEstorno(_Entrada):
    motivo: str = Field(min_length=1, max_length=1000)
    substituto: Optional[RegistroCreate] = None


class FechamentoCreate(_Entrada):
    residente_id: str
    dia: date
    observacao: Optional[str] = Field(None, max_length=2000)


class FechamentoEstorno(_Entrada):
    motivo: str = Field(min_length=1, max_length=1000)


class RegistroResponse(BaseModel):
    id: str
    residente_id: str
    tipo: str
    via: str
    volume_ml: Optional[int] = None
    medida: Optional[str] = None
    sem_medida: bool
    ocorrido_em: datetime
    registrado_em: datetime
    autor_id: str
    autor_nome: Optional[str] = None
    observacao: Optional[str] = None
    estornado_em: Optional[datetime] = None
    estornado_por: Optional[str] = None
    motivo_estorno: Optional[str] = None
    substitui_id: Optional[str] = None
    substituto: Optional["RegistroResponse"] = None


class FechamentoResponse(BaseModel):
    id: str
    residente_id: str
    periodo_inicio: datetime
    periodo_fim: datetime
    total_entrada_ml: int
    total_saida_ml: int
    saldo_ml: int
    registros: int
    saidas_sem_medida: int
    observacao: Optional[str] = None
    fechado_por: str
    fechado_por_nome: Optional[str] = None
    fechado_em: datetime
    estornado_em: Optional[datetime] = None
    estornado_por: Optional[str] = None
    motivo_estorno: Optional[str] = None


class Totais(BaseModel):
    entrada_ml: int = 0
    saida_ml: int = 0
    saldo_ml: int = 0
    registros: int = 0
    saidas_sem_medida: int = 0


class Subtotal(BaseModel):
    chave: str
    entrada_ml: int = 0
    saida_ml: int = 0
    registros: int = 0


class ConsolidadoResponse(BaseModel):
    residente_id: str
    dia: date
    hora_inicio: int
    periodo_inicio: datetime
    periodo_fim: datetime
    aberto: bool
    pode_fechar: bool
    totais: Totais
    por_turno: list[Subtotal]
    por_via: list[Subtotal]
    fechamento: Optional[FechamentoResponse] = None
    registros: list[RegistroResponse]
    # Medidas rápidas da ILPI, para a tela de registro (quem lê o balanço não precisa ler Configurações).
    medidas: list[MedidaRapida] = []


# ---- apoio ----

def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(valor: Optional[datetime]) -> Optional[datetime]:
    if valor is None:
        return None
    return valor.replace(tzinfo=timezone.utc) if valor.tzinfo is None else valor.astimezone(timezone.utc)


def _data(obj) -> dict:
    return {c.key: _utc(v) if isinstance(v, datetime) else v
            for c in obj.__table__.columns for v in [getattr(obj, c.key)]}


def _falha(mensagem: str, status: int = 409):
    raise HTTPException(status_code=status, detail={
        "code": BALANCO_CONFLITO if status == 409 else BALANCO_INVALIDO, "message": mensagem})


def _nao_encontrado():
    raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso nao encontrado"})


@asynccontextmanager
async def _escrita(db: AsyncSession):
    try:
        yield
        await db.commit()
    except (IntegrityError, OperationalError) as exc:
        await db.rollback()
        original = exc.orig
        codigo = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        texto = str(original).lower()
        restricao = getattr(getattr(original, "diag", None), "constraint_name", "") or ""
        unico = any(nome in texto or nome == restricao for nome in (
            "uq_bh_fechamento_vigente", "uq_bh_registro_substitui",
            "unique constraint failed: balanco_hidrico_fechamentos",
            "unique constraint failed: balanco_hidrico_registros.substitui_id"))
        sqlite_code = getattr(original, "sqlite_errorcode", 0) or 0
        trava = codigo in {"40001", "40P01", "55P03"} or (sqlite_code & 255) in {5, 6}
        if unico or trava:
            _falha("Conflito concorrente; recarregue o balanço antes de tentar novamente")
        raise
    except Exception:
        await db.rollback()
        raise


async def _audit(db, obj, context, request, acao, antes=None):
    await db.flush()
    add_audit(db, acao=f"{obj.__tablename__}.{acao}", entidade=obj.__tablename__, registro_id=obj.id,
              usuario_id=context.user.id, ilpi_id=context.ilpi_id,
              valores_anteriores=antes, valores_posteriores=_data(obj), request=request)


async def _residente(db, residente_id: str, context, *, travar: bool = False) -> m.Residente:
    """Residente da ILPI da sessão (404 fora dela). Com ``travar``, serializa registro e fechamento."""
    consulta = select(m.Residente).where(m.Residente.id == residente_id, m.Residente.instituicao_id == context.ilpi_id)
    if travar:
        consulta = consulta.with_for_update()
    residente = (await db.execute(consulta)).scalar_one_or_none()
    if residente is None:
        _nao_encontrado()
    return residente


async def hora_inicio(db, ilpi_id: str) -> int:
    params = await db.get(m.ParametrosIlpi, ilpi_id)
    valor = getattr(params, "balanco_hidrico_hora_inicio", None) if params else None
    return HORA_INICIO_PADRAO if valor is None else valor


async def medidas_da_ilpi(db, ilpi_id: str) -> list[dict]:
    params = await db.get(m.ParametrosIlpi, ilpi_id)
    return list(getattr(params, "balanco_hidrico_medidas", None) or []) if params else []


def periodo(dia: date, hora: int, fuso: ZoneInfo) -> tuple[datetime, datetime]:
    """[início, fim) do balanço do ``dia``, em UTC: de ``hora`` local do dia à mesma hora do dia seguinte."""
    inicio = datetime.combine(dia, time(hora), tzinfo=fuso)
    fim = datetime.combine(dia + timedelta(days=1), time(hora), tzinfo=fuso)
    return inicio.astimezone(timezone.utc), fim.astimezone(timezone.utc)


def dia_do_instante(instante: datetime, hora: int, fuso: ZoneInfo) -> date:
    local = instante.astimezone(fuso)
    return local.date() if local.hour >= hora else local.date() - timedelta(days=1)


def turno(instante: datetime, fuso: ZoneInfo) -> str:
    h = instante.astimezone(fuso).hour
    for nome, de, ate in TURNOS:
        if de <= h < ate:
            return nome
    return "noite"


async def _fechamento_vigente(db, context, residente_id: str, inicio: datetime) -> Optional[m.BalancoHidricoFechamento]:
    return (await db.execute(select(m.BalancoHidricoFechamento).where(
        m.BalancoHidricoFechamento.ilpi_id == context.ilpi_id,
        m.BalancoHidricoFechamento.residente_id == residente_id,
        m.BalancoHidricoFechamento.periodo_inicio == inicio,
        m.BalancoHidricoFechamento.estornado_em.is_(None)))).scalar_one_or_none()


async def _exigir_periodo_aberto(db, context, residente_id: str, instante: datetime, hora: int, fuso: ZoneInfo):
    inicio, _ = periodo(dia_do_instante(instante, hora, fuso), hora, fuso)
    if await _fechamento_vigente(db, context, residente_id, inicio) is not None:
        _falha("O balanço deste período já foi fechado. Para corrigir, a Enfermagem estorna o fechamento antes.")


def _validar_instante(ocorrido: datetime, agora: datetime):
    if ocorrido > agora:
        _falha("O horário não pode estar no futuro", 422)
    if ocorrido < agora - JANELA_ATRASO:
        _falha("Só é possível registrar até 24 horas para trás", 422)


async def _registrar(db, payload: RegistroCreate, context, request, agora, substitui_id=None) -> m.BalancoHidricoRegistro:
    volume, medida = payload.volume_ml, None
    if payload.medida is not None:
        escolhida = next((x for x in await medidas_da_ilpi(db, context.ilpi_id)
                          if x.get("nome", "").casefold() == payload.medida.casefold()), None)
        if escolhida is None:
            _falha("Esta medida não está configurada pela ILPI; informe o volume em mL", 422)
        volume, medida = escolhida["volume_ml"], escolhida["nome"]
    obj = m.BalancoHidricoRegistro(
        ilpi_id=context.ilpi_id, residente_id=payload.residente_id, tipo=payload.tipo, via=payload.via,
        volume_ml=volume, medida=medida, sem_medida=payload.sem_medida, ocorrido_em=_utc(payload.ocorrido_em),
        registrado_em=agora, autor_id=context.user.id, observacao=payload.observacao or None, substitui_id=substitui_id)
    db.add(obj)
    await _audit(db, obj, context, request, "registrar")
    return obj


def totalizar(registros) -> Totais:
    t = Totais()
    for r in registros:
        t.registros += 1
        if r.sem_medida:
            t.saidas_sem_medida += 1
        elif r.tipo == "entrada":
            t.entrada_ml += r.volume_ml
        else:
            t.saida_ml += r.volume_ml
    t.saldo_ml = t.entrada_ml - t.saida_ml
    return t


def _subtotais(registros, chave_de) -> list[Subtotal]:
    grupos: dict[str, Subtotal] = {}
    for r in registros:
        s = grupos.setdefault(chave_de(r), Subtotal(chave=chave_de(r)))
        s.registros += 1
        if not r.sem_medida:
            if r.tipo == "entrada":
                s.entrada_ml += r.volume_ml
            else:
                s.saida_ml += r.volume_ml
    return list(grupos.values())


async def _nomes(db, ids) -> dict[str, str]:
    ids = {i for i in ids if i}
    return dict((await db.execute(select(m.User.id, m.User.nome).where(m.User.id.in_(ids)))).all()) if ids else {}


def _registro_resposta(r, nomes) -> dict:
    return {**_data(r), "autor_nome": nomes.get(r.autor_id)}


def _fechamento_resposta(f, nomes) -> dict:
    return {**_data(f), "fechado_por_nome": nomes.get(f.fechado_por)}


# ---- rotas ----

@balanco_router.get("/residentes/{residente_id}", response_model=ConsolidadoResponse)
async def consolidado(residente_id: str, dia: Optional[date] = Query(None), db: AsyncSession = Depends(get_db),
                      context: SecurityContext = Depends(require_permission("balanco_hidrico:ler"))):
    """Período do ``dia`` (padrão: o período em curso), com totais, subtotais e registros."""
    await _residente(db, residente_id, context)
    fuso, hora, agora = await fuso_da_ilpi(db, context.ilpi_id), await hora_inicio(db, context.ilpi_id), _agora()
    dia = dia or dia_do_instante(agora, hora, fuso)
    inicio, fim = periodo(dia, hora, fuso)
    todos = (await db.scalars(select(m.BalancoHidricoRegistro).where(
        m.BalancoHidricoRegistro.ilpi_id == context.ilpi_id, m.BalancoHidricoRegistro.residente_id == residente_id,
        m.BalancoHidricoRegistro.ocorrido_em >= inicio, m.BalancoHidricoRegistro.ocorrido_em < fim,
    ).order_by(m.BalancoHidricoRegistro.ocorrido_em, m.BalancoHidricoRegistro.id))).all()
    vigentes = [r for r in todos if r.estornado_em is None]
    fechamento = await _fechamento_vigente(db, context, residente_id, inicio)
    nomes = await _nomes(db, {r.autor_id for r in todos} | ({fechamento.fechado_por} if fechamento else set()))
    return {
        "residente_id": residente_id, "dia": dia, "hora_inicio": hora,
        "periodo_inicio": inicio, "periodo_fim": fim, "aberto": agora < fim,
        "pode_fechar": agora >= fim and fechamento is None,
        "totais": totalizar(vigentes),
        "por_turno": _subtotais(vigentes, lambda r: turno(_utc(r.ocorrido_em), fuso)),
        "por_via": _subtotais(vigentes, lambda r: f"{r.tipo}:{r.via}"),
        "fechamento": _fechamento_resposta(fechamento, nomes) if fechamento else None,
        "registros": [_registro_resposta(r, nomes) for r in todos],
        "medidas": await medidas_da_ilpi(db, context.ilpi_id),
    }


@balanco_router.post("/registros", response_model=RegistroResponse, status_code=201)
async def registrar(payload: RegistroCreate, request: Request, db: AsyncSession = Depends(get_db),
                    context: SecurityContext = Depends(require_permission("balanco_hidrico:registrar"))):
    async with _escrita(db):
        residente = await _residente(db, payload.residente_id, context, travar=True)
        if residente.situacao in SITUACOES_SAIDA:
            _falha("Residente que saiu da ILPI não recebe registro de balanço")
        agora = _agora()
        ocorrido = _utc(payload.ocorrido_em)
        _validar_instante(ocorrido, agora)
        fuso, hora = await fuso_da_ilpi(db, context.ilpi_id), await hora_inicio(db, context.ilpi_id)
        await _exigir_periodo_aberto(db, context, residente.id, ocorrido, hora, fuso)
        obj = await _registrar(db, payload, context, request, agora)
        resultado = _registro_resposta(obj, {context.user.id: context.user.nome})
    return resultado


@balanco_router.post("/registros/{registro_id}/estornar", response_model=RegistroResponse)
async def estornar_registro(registro_id: str, payload: RegistroEstorno, request: Request,
                            db: AsyncSession = Depends(get_db),
                            context: SecurityContext = Depends(require_permission("balanco_hidrico:corrigir"))):
    async with _escrita(db):
        original = (await db.execute(select(m.BalancoHidricoRegistro).where(
            m.BalancoHidricoRegistro.id == registro_id,
            m.BalancoHidricoRegistro.ilpi_id == context.ilpi_id))).scalar_one_or_none()
        if original is None:
            _nao_encontrado()
        await _residente(db, original.residente_id, context, travar=True)
        await db.refresh(original)
        if original.estornado_em is not None:
            _falha("Registro já estornado")
        agora = _agora()
        fuso, hora = await fuso_da_ilpi(db, context.ilpi_id), await hora_inicio(db, context.ilpi_id)
        await _exigir_periodo_aberto(db, context, original.residente_id, _utc(original.ocorrido_em), hora, fuso)
        if payload.substituto is not None:
            if payload.substituto.residente_id != original.residente_id:
                _falha("O substituto deve ser do mesmo residente", 422)
            ocorrido = _utc(payload.substituto.ocorrido_em)
            _validar_instante(ocorrido, agora)
            await _exigir_periodo_aberto(db, context, original.residente_id, ocorrido, hora, fuso)
        antes = _data(original)
        original.estornado_em, original.estornado_por, original.motivo_estorno = agora, context.user.id, payload.motivo.strip()
        # Flush do estorno antes do substituto: libera o índice parcial do substituto.
        await _audit(db, original, context, request, "estornar", antes)
        nomes = await _nomes(db, {original.autor_id, context.user.id})
        resultado = _registro_resposta(original, nomes)
        if payload.substituto is not None:
            substituto = await _registrar(db, payload.substituto, context, request, agora, substitui_id=original.id)
            resultado["substituto"] = _registro_resposta(substituto, nomes)
    return resultado


@balanco_router.post("/fechamentos", response_model=FechamentoResponse, status_code=201)
async def fechar(payload: FechamentoCreate, request: Request, db: AsyncSession = Depends(get_db),
                 context: SecurityContext = Depends(require_permission("balanco_hidrico:fechar"))):
    async with _escrita(db):
        await _residente(db, payload.residente_id, context, travar=True)
        agora = _agora()
        fuso, hora = await fuso_da_ilpi(db, context.ilpi_id), await hora_inicio(db, context.ilpi_id)
        inicio, fim = periodo(payload.dia, hora, fuso)
        if agora < fim:
            _falha("O período ainda não terminou; o balanço fecha depois do fim das 24 h")
        if await _fechamento_vigente(db, context, payload.residente_id, inicio) is not None:
            _falha("Este período já está fechado")
        vigentes = (await db.scalars(select(m.BalancoHidricoRegistro).where(
            m.BalancoHidricoRegistro.ilpi_id == context.ilpi_id,
            m.BalancoHidricoRegistro.residente_id == payload.residente_id,
            m.BalancoHidricoRegistro.ocorrido_em >= inicio, m.BalancoHidricoRegistro.ocorrido_em < fim,
            m.BalancoHidricoRegistro.estornado_em.is_(None)))).all()
        t = totalizar(vigentes)
        obj = m.BalancoHidricoFechamento(
            ilpi_id=context.ilpi_id, residente_id=payload.residente_id, periodo_inicio=inicio, periodo_fim=fim,
            total_entrada_ml=t.entrada_ml, total_saida_ml=t.saida_ml, saldo_ml=t.saldo_ml, registros=t.registros,
            saidas_sem_medida=t.saidas_sem_medida, observacao=payload.observacao or None,
            fechado_por=context.user.id, fechado_em=agora)
        db.add(obj)
        await _audit(db, obj, context, request, "fechar")
        resultado = _fechamento_resposta(obj, {context.user.id: context.user.nome})
    return resultado


@balanco_router.post("/fechamentos/{fechamento_id}/estornar", response_model=FechamentoResponse)
async def estornar_fechamento(fechamento_id: str, payload: FechamentoEstorno, request: Request,
                              db: AsyncSession = Depends(get_db),
                              context: SecurityContext = Depends(require_permission("balanco_hidrico:fechar"))):
    async with _escrita(db):
        obj = (await db.execute(select(m.BalancoHidricoFechamento).where(
            m.BalancoHidricoFechamento.id == fechamento_id,
            m.BalancoHidricoFechamento.ilpi_id == context.ilpi_id))).scalar_one_or_none()
        if obj is None:
            _nao_encontrado()
        await _residente(db, obj.residente_id, context, travar=True)
        await db.refresh(obj)
        if obj.estornado_em is not None:
            _falha("Fechamento já estornado")
        antes = _data(obj)
        obj.estornado_em, obj.estornado_por, obj.motivo_estorno = _agora(), context.user.id, payload.motivo.strip()
        await _audit(db, obj, context, request, "estornar", antes)
        resultado = _fechamento_resposta(obj, await _nomes(db, {obj.fechado_por}))
    return resultado


@balanco_router.get("/residentes/{residente_id}/fechamentos", response_model=list[FechamentoResponse])
async def listar_fechamentos(residente_id: str, limit: int = Query(30, ge=1, le=200), db: AsyncSession = Depends(get_db),
                             context: SecurityContext = Depends(require_permission("balanco_hidrico:ler"))):
    """Histórico, do mais recente ao mais antigo, inclusive os estornados (nada some)."""
    await _residente(db, residente_id, context)
    itens = (await db.scalars(select(m.BalancoHidricoFechamento).where(
        m.BalancoHidricoFechamento.ilpi_id == context.ilpi_id,
        m.BalancoHidricoFechamento.residente_id == residente_id,
    ).order_by(m.BalancoHidricoFechamento.periodo_inicio.desc(), m.BalancoHidricoFechamento.fechado_em.desc())
        .limit(limit))).all()
    nomes = await _nomes(db, {f.fechado_por for f in itens})
    return [_fechamento_resposta(f, nomes) for f in itens]
