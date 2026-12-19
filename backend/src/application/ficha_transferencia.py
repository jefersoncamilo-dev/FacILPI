"""#439 (Fase B, S4.2a): ficha de transferência hospitalar.

Um agregado só de leitura para acompanhar o residente ao hospital (SAMU, UPA,
pronto atendimento). Chave própria ``ficha_transferencia:emitir`` (migration
``ficha_transferencia``), porque quem emite à noite pode ser o cuidador, que não tem
``prescricoes:ler`` nem ``familiares:ler``: a ficha não depende das chaves de
cada seção (D5).

Seções, todas do tenant da sessão:
- identificação: nome, nome social, data de nascimento, CNS e CPF (D7), e a
  internação em andamento, se houver;
- grau de dependência ativo;
- alergias ativas (042);
- prescrições ativas e vigentes no dia local da ILPI, com a posologia (horários, "a cada X h" ou "se
  necessário" com a indicação);
- últimos sinais vitais não estornados;
- contatos: familiares, curador da representação vigente (056) e médico que
  acompanha (052), com vínculo e funcionário ativos;
- ILPI: nome, telefone e endereço.

Seção vazia volta com aviso explícito, nunca omitida. ``emitida_em`` e
``emitida_por`` vêm da sessão. Cada emissão grava uma linha
``ficha_transferencia.emitida`` com as seções, sem valores clínicos (padrão
``prontuario.acesso``). O médico sem vínculo ativo recebe 403 como nas demais
rotas do residente (052). Nada exige médico escalado no turno (DECISOES_PO 2).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m
from ..infrastructure.database import get_db
from .audit import add_audit
from .internacao import HOSPITALIZACAO
from .security import RESOURCE_NOT_FOUND, SecurityContext, require_ilpi_context, require_permission
from .tempo import agora_local, fuso_da_ilpi
from .vinculo_medico import exigir_vinculo_medico

EMITIR = "ficha_transferencia:emitir"
ULTIMOS_SINAIS = 3

router = APIRouter(prefix="/residentes", tags=["ficha-transferencia"], dependencies=[Depends(require_ilpi_context)])

AVISOS = {
    "grau": "Sem grau de dependência registrado",
    "alergias": "Sem alergia registrada",
    "prescricoes": "Sem prescrição ativa",
    "sinais_vitais": "Sem sinais vitais registrados",
    "familiares": "Sem familiar cadastrado",
    "curador": "Sem curador registrado",
    "medico": "Sem médico que acompanha registrado",
}


class Identificacao(BaseModel):
    nome: str
    nome_social: Optional[str] = None
    data_nascimento: Optional[date] = None
    cns: Optional[str] = None
    cpf: Optional[str] = None
    internado_desde: Optional[datetime] = None


class Grau(BaseModel):
    classificacao: str
    confirmado_em: Optional[datetime] = None


class Alergia(BaseModel):
    tipo: str
    substancia: Optional[str] = None
    gravidade: Optional[str] = None
    reacao: Optional[str] = None


class PrescricaoAtiva(BaseModel):
    medicamento: str
    dose: Optional[str] = None
    unidade: Optional[str] = None
    via: Optional[str] = None
    tipo_posologia: str
    posologia: str
    horarios: list[str] = []
    sos_indicacao: Optional[str] = None
    orientacoes: Optional[str] = None


class SinalVitalFicha(BaseModel):
    data: Optional[datetime] = None
    temperatura: Optional[float] = None
    pressao_sistolica: Optional[int] = None
    pressao_diastolica: Optional[int] = None
    frequencia_cardiaca: Optional[int] = None
    frequencia_respiratoria: Optional[int] = None
    saturacao: Optional[float] = None
    glicemia: Optional[float] = None


class Contato(BaseModel):
    nome: str
    parentesco: Optional[str] = None
    telefone: Optional[str] = None


class Medico(BaseModel):
    nome: str
    conselho: Optional[str] = None
    telefone: Optional[str] = None


class Ilpi(BaseModel):
    nome: str
    telefone: Optional[str] = None
    endereco: Optional[str] = None


class Secao(BaseModel):
    """Lista da seção; vazia, ``aviso`` diz por quê (nunca omitida)."""
    itens: list
    aviso: Optional[str] = None


class FichaTransferencia(BaseModel):
    identificacao: Identificacao
    grau: Secao
    alergias: Secao
    prescricoes: Secao
    sinais_vitais: Secao
    familiares: Secao
    curador: Secao
    medico: Secao
    ilpi: Ilpi
    emitida_em: datetime
    emitida_por: str


def _secao(nome: str, itens: list) -> Secao:
    return Secao(itens=itens, aviso=None if itens else AVISOS[nome])


def _conselho(conselho, numero, uf) -> Optional[str]:
    texto = " ".join(x for x in (conselho, numero) if x)
    return f"{texto}/{uf}" if texto and uf else (texto or None)


def _posologia(p: m.Prescricao, horarios: list[str]) -> str:
    if p.tipo_posologia == "se_necessario":
        partes = ["Se necessário"]
        if p.sos_intervalo_minimo_min:
            h, mnt = divmod(p.sos_intervalo_minimo_min, 60)
            partes.append(f"intervalo mínimo {h} h" + (f" {mnt} min" if mnt else "") if h else f"intervalo mínimo {mnt} min")
        if p.sos_max_doses_24h:
            partes.append(f"até {p.sos_max_doses_24h} em 24 h")
        return ", ".join(partes)
    if p.tipo_posologia == "intervalo" and p.intervalo_horas:
        return f"A cada {p.intervalo_horas} h" + (f": {', '.join(horarios)}" if horarios else "")
    return ", ".join(horarios) if horarios else (p.frequencia or "")


async def _prescricoes(db, ilpi, residente_id, hoje: date) -> list[PrescricaoAtiva]:
    # Vigente no dia local da ILPI, como na materializacao das doses (inicio <= hoje <= termino).
    prescricoes = (await db.scalars(select(m.Prescricao).where(
        m.Prescricao.ilpi_id == ilpi, m.Prescricao.residente_id == residente_id, m.Prescricao.situacao == "ativa",
        m.Prescricao.inicio <= hoje, or_(m.Prescricao.termino.is_(None), m.Prescricao.termino >= hoje),
    ).order_by(m.Prescricao.created_at, m.Prescricao.id))).all()
    if not prescricoes:
        return []
    programacoes = {p.prescricao_id: p for p in (await db.scalars(select(m.ProgramacaoMedicacao).where(
        m.ProgramacaoMedicacao.ilpi_id == ilpi, m.ProgramacaoMedicacao.situacao == "ativa",
        m.ProgramacaoMedicacao.prescricao_id.in_([p.id for p in prescricoes])))).all()}
    saida = []
    for p in prescricoes:
        programacao = programacoes.get(p.id)
        horarios = sorted(programacao.horarios or []) if programacao else sorted(p.horarios or [])
        snapshot = p.medicamento_snapshot or {}
        nome = " ".join(x for x in (snapshot.get("nome"), snapshot.get("concentracao")) if x) or "Medicamento"
        saida.append(PrescricaoAtiva(
            medicamento=nome, dose=p.dose, unidade=p.unidade, via=p.via, tipo_posologia=p.tipo_posologia,
            posologia=_posologia(p, horarios), horarios=[] if p.tipo_posologia == "se_necessario" else horarios,
            sos_indicacao=p.sos_indicacao if p.tipo_posologia == "se_necessario" else None,
            orientacoes=p.orientacoes))
    return saida


async def _curador(db, ilpi, residente_id) -> list[Contato]:
    rep = (await db.scalars(select(m.RepresentacaoLegal).where(
        m.RepresentacaoLegal.ilpi_id == ilpi, m.RepresentacaoLegal.residente_id == residente_id,
        m.RepresentacaoLegal.registro == "vigente", m.RepresentacaoLegal.situacao == "tem"))).first()
    if rep is None or not rep.curador_familiar_id:
        return []
    familiar = (await db.scalars(select(m.Familiar).where(
        m.Familiar.id == rep.curador_familiar_id, m.Familiar.ilpi_id == ilpi,
        m.Familiar.residente_id == residente_id))).first()
    return [Contato(nome=familiar.nome, parentesco=familiar.parentesco, telefone=familiar.telefone)] if familiar else []


async def _medicos(db, ilpi, residente_id) -> list[Medico]:
    linhas = (await db.execute(select(m.Funcionario).join(
        m.ResidenteMedico, (m.ResidenteMedico.funcionario_id == m.Funcionario.id)
        & (m.ResidenteMedico.ilpi_id == m.Funcionario.ilpi_id)).where(
        m.ResidenteMedico.ilpi_id == ilpi, m.ResidenteMedico.residente_id == residente_id,
        m.ResidenteMedico.situacao == "ativo", m.Funcionario.situacao == "ativo").order_by(m.Funcionario.nome, m.Funcionario.id))).scalars().all()
    return [Medico(nome=f.nome, conselho=_conselho(f.conselho_profissional, f.numero_conselho, f.uf_conselho),
                   telefone=f.telefone) for f in linhas]


@router.get("/{residente_id}/ficha-transferencia", response_model=FichaTransferencia)
async def emitir_ficha(residente_id: str, request: Request, db: AsyncSession = Depends(get_db),
                       context: SecurityContext = Depends(require_permission(EMITIR))):
    ilpi = context.ilpi_id
    residente = (await db.scalars(select(m.Residente).where(
        m.Residente.id == residente_id, m.Residente.instituicao_id == ilpi))).first()
    if residente is None:
        raise HTTPException(status_code=404, detail={"code": RESOURCE_NOT_FOUND, "message": "Recurso não encontrado"})
    await exigir_vinculo_medico(db, context, residente.id, request)

    internacao = (await db.scalars(select(m.Ausencia).where(
        m.Ausencia.instituicao_id == ilpi, m.Ausencia.residente_id == residente.id,
        m.Ausencia.tipo == HOSPITALIZACAO, m.Ausencia.data_fim.is_(None)))).first()
    grau = (await db.scalars(select(m.GrauDependencia).where(
        m.GrauDependencia.ilpi_id == ilpi, m.GrauDependencia.residente_id == residente.id,
        m.GrauDependencia.situacao == "ativo").order_by(m.GrauDependencia.created_at.desc()))).first()
    alergias = (await db.scalars(select(m.AlergiaResidente).where(
        m.AlergiaResidente.ilpi_id == ilpi, m.AlergiaResidente.residente_id == residente.id,
        m.AlergiaResidente.inativada_em.is_(None)).order_by(m.AlergiaResidente.created_at, m.AlergiaResidente.id))).all()
    sinais = (await db.scalars(select(m.SinalVital).where(
        m.SinalVital.ilpi_id == ilpi, m.SinalVital.residente_id == residente.id, m.SinalVital.estornado_em.is_(None),
    ).order_by(m.SinalVital.data.desc(), m.SinalVital.id).limit(ULTIMOS_SINAIS))).all()
    familiares = (await db.scalars(select(m.Familiar).where(
        m.Familiar.ilpi_id == ilpi, m.Familiar.residente_id == residente.id).order_by(m.Familiar.nome, m.Familiar.id))).all()
    instituicao = await db.get(m.Instituicao, ilpi)
    emitida_em = datetime.now(timezone.utc)
    hoje = agora_local(await fuso_da_ilpi(db, ilpi), emitida_em).date()

    endereco = ", ".join(x for x in (instituicao.endereco, " - ".join(y for y in (instituicao.municipio, instituicao.uf) if y))
                         if x) if instituicao else None
    ficha = FichaTransferencia(
        identificacao=Identificacao(
            nome=residente.nome, nome_social=residente.nome_social, data_nascimento=residente.data_nascimento,
            cns=residente.cns, cpf=residente.cpf, internado_desde=internacao.data_inicio if internacao else None),
        grau=_secao("grau", [Grau(classificacao=grau.classificacao, confirmado_em=grau.confirmado_em)] if grau else []),
        alergias=_secao("alergias", [Alergia(tipo=a.tipo, substancia=a.substancia, gravidade=a.gravidade, reacao=a.reacao)
                                     for a in alergias]),
        prescricoes=_secao("prescricoes", await _prescricoes(db, ilpi, residente.id, hoje)),
        sinais_vitais=_secao("sinais_vitais", [SinalVitalFicha.model_validate(sv, from_attributes=True) for sv in sinais]),
        familiares=_secao("familiares", [Contato(nome=f.nome, parentesco=f.parentesco, telefone=f.telefone)
                                         for f in familiares]),
        curador=_secao("curador", await _curador(db, ilpi, residente.id)),
        medico=_secao("medico", await _medicos(db, ilpi, residente.id)),
        ilpi=Ilpi(nome=(instituicao.nome_fantasia or instituicao.razao_social) if instituicao else "",
                  telefone=instituicao.telefone if instituicao else None, endereco=endereco or None),
        emitida_em=emitida_em,
        emitida_por=context.user.nome,
    )
    # Uma linha por emissão, sem valor clínico: só quais seções saíram e quais vazias.
    secoes = [nome for nome in AVISOS]
    add_audit(db, acao="ficha_transferencia.emitida", entidade="residentes", registro_id=residente.id,
              usuario_id=context.user.id, ilpi_id=ilpi, request=request,
              valores_posteriores={"secoes": ["identificacao", *secoes, "ilpi"],
                                   "vazias": [nome for nome in secoes if getattr(ficha, nome).aviso]})
    await db.commit()
    return ficha
