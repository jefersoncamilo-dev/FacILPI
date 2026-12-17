"""Corrige programações antigas gravadas com fuso diferente do da ILPI (revalidação 16/12).

Antes do E1.1 (#371) a ativação de prescrição e a programação de cuidado do PAIS
gravavam o fuso do navegador (``UTC``). A geração diária continuou usando esse
fuso: "08:00" virava 08:00Z, 05:00 em Brasília, inclusive em doses geradas
depois do deploy. A API e a trava em ``application.tempo`` impedem programação
nova com fuso errado; este script corrige as antigas.

Uso (contra o banco de ``DATABASE_URL``; os guards de banco continuam valendo):

    python -m src.scripts.corrigir_fuso_programacoes                  # lista todas as ILPIs (simulação)
    python -m src.scripts.corrigir_fuso_programacoes --ilpi-id <ILPI>  # simulação de uma ILPI
    python -m src.scripts.corrigir_fuso_programacoes --ilpi-id <ILPI> \\
        --operador-email <gestor@...> --motivo "<texto>" --aplicar

Regras:
- Sem ``--aplicar`` só mostra o plano; nada é gravado.
- Só programações ativas cujo fuso difere do fuso da ILPI.
- Nada é apagado. Dose ou cuidado com qualquer registro (mesmo estornado) nunca
  é alterado. Item já registrado cujo horário corrigido ainda está por vir é
  listado em "Atenção" e o horário corrigido dele NÃO é gerado de novo, para não
  duplicar a dose dada.
- Item previsto, sem registro, que ficaria no futuro (no horário gravado ou no
  corrigido) é cancelado com o motivo informado e gerado de novo no horário certo.
- Item previsto já no horário certo (por coincidência) é mantido.
- Item passado e sem registro fica como está (histórico); só é contado.
- Cada cancelamento, geração e a troca de fuso vão para a auditoria em nome do
  operador. Tudo de uma ILPI é gravado numa transação só.
- Idempotente: rodar de novo não encontra mais nada a corrigir.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..application import medicacao as med
from ..application import rotina as rot
from ..application.audit import add_audit
from ..application.tempo import zona
from ..infrastructure import models as m

ORIGEM = "script_corrigir_fuso_programacoes"


@dataclass
class Correcao:
    modulo: str                     # "medicacao" | "cuidado"
    programacao_id: str
    residente: str
    descricao: str
    fuso_gravado: str
    horarios: list[str]
    cancelar: list[tuple[str, datetime]] = field(default_factory=list)
    gerar: list[datetime] = field(default_factory=list)
    registrados_futuros: list[tuple[str, datetime]] = field(default_factory=list)
    mantidos: int = 0
    passados: int = 0
    gera_futuro: bool = True
    cobertura_ate: datetime | None = None


@dataclass
class PlanoIlpi:
    ilpi_id: str
    nome: str
    fuso: str
    correcoes: list[Correcao] = field(default_factory=list)


def _corrigido(instante: datetime, antigo: ZoneInfo, novo: ZoneInfo, local_time) -> datetime:
    local = instante.astimezone(antigo)
    try:
        return local_time(local.date(), local.strftime("%H:%M"), novo)
    except HTTPException:  # horário inexistente/ambíguo no fuso novo
        return instante


def _classificar(correcao, itens, alvos, antigo, novo, agora, local_time):
    """itens: (id, previsto_em, situacao, registrado)."""
    ocupados, pular = set(), set()
    for item_id, previsto, situacao, registrado in itens:
        previsto = med._utc(previsto)
        ocupados.add(previsto)
        if situacao != "prevista":
            continue
        corrigido = _corrigido(previsto, antigo, novo, local_time)
        if previsto in alvos:
            correcao.mantidos += 1
        elif registrado:
            if corrigido >= agora:
                correcao.registrados_futuros.append((item_id, previsto))
                pular.add(corrigido)
        elif previsto >= agora or corrigido >= agora:
            correcao.cancelar.append((item_id, previsto))
        else:
            correcao.passados += 1
    correcao.gerar = sorted(alvo for alvo in alvos if alvo not in ocupados and alvo not in pular)


def _copia(programacao, fuso):
    dados = {coluna.key: getattr(programacao, coluna.key) for coluna in programacao.__table__.columns}
    return SimpleNamespace(**{**dados, "timezone": fuso, "cobertura_ate": None})


async def _planejar_medicacao(db, ilpi_id, fuso, agora, nomes):
    novo = ZoneInfo(fuso)
    linhas = (await db.execute(select(m.ProgramacaoMedicacao, m.Prescricao).join(
        m.Prescricao, (m.Prescricao.id == m.ProgramacaoMedicacao.prescricao_id)
        & (m.Prescricao.ilpi_id == m.ProgramacaoMedicacao.ilpi_id)).where(
        m.ProgramacaoMedicacao.ilpi_id == ilpi_id, m.ProgramacaoMedicacao.situacao == "ativa",
        m.ProgramacaoMedicacao.timezone != fuso).order_by(m.ProgramacaoMedicacao.created_at))).all()
    correcoes = []
    for programacao, prescricao in linhas:
        snapshot = prescricao.medicamento_snapshot or {}
        correcao = Correcao("medicacao", programacao.id, nomes.get(programacao.residente_id, programacao.residente_id),
                            snapshot.get("nome") or prescricao.medicamento_id, programacao.timezone,
                            list(programacao.horarios), gera_futuro=prescricao.situacao == "ativa")
        copia = _copia(programacao, fuso)
        inicio, fim = med._janela(copia, agora, agora)
        alvos = set(med._instantes(copia, inicio, fim)) if correcao.gera_futuro and inicio < fim else set()
        correcao.cobertura_ate = fim if correcao.gera_futuro and inicio < fim else None
        registrado = exists().where(m.Administracao.dose_prevista_id == m.DosePrevista.id,
                                    m.Administracao.ilpi_id == m.DosePrevista.ilpi_id)
        itens = (await db.execute(select(m.DosePrevista.id, m.DosePrevista.previsto_em, m.DosePrevista.situacao,
                                         registrado).where(
            m.DosePrevista.programacao_id == programacao.id, m.DosePrevista.ilpi_id == ilpi_id))).all()
        _classificar(correcao, itens, alvos, ZoneInfo(programacao.timezone), novo, agora, med._local_time)
        correcoes.append(correcao)
    return correcoes


async def _planejar_cuidado(db, ilpi_id, fuso, agora, nomes):
    novo = ZoneInfo(fuso)
    linhas = (await db.execute(select(m.ProgramacaoCuidado, m.PlanoCuidados, m.PaisIntervencao.descricao).join(
        m.PlanoCuidados, (m.PlanoCuidados.id == m.ProgramacaoCuidado.plano_id)
        & (m.PlanoCuidados.ilpi_id == m.ProgramacaoCuidado.ilpi_id)).join(
        m.PaisIntervencao, m.PaisIntervencao.id == m.ProgramacaoCuidado.intervencao_id).where(
        m.ProgramacaoCuidado.ilpi_id == ilpi_id, m.ProgramacaoCuidado.situacao == "ativa",
        m.ProgramacaoCuidado.timezone != fuso).order_by(m.ProgramacaoCuidado.created_at))).all()
    correcoes = []
    for programacao, plano, descricao in linhas:
        correcao = Correcao("cuidado", programacao.id, nomes.get(programacao.residente_id, programacao.residente_id),
                            descricao, programacao.timezone, list(programacao.horarios),
                            gera_futuro=plano.situacao == "vigente")
        alvos = set()
        if correcao.gera_futuro:
            copia = _copia(programacao, fuso)
            inicio, fim = rot._janela(copia, plano, agora, agora)
            if inicio < fim:
                alvos = set(rot._instantes(copia, inicio, fim))
                correcao.cobertura_ate = fim
        registrado = exists().where(m.ExecucaoCuidado.ocorrencia_id == m.OcorrenciaCuidado.id,
                                    m.ExecucaoCuidado.ilpi_id == m.OcorrenciaCuidado.ilpi_id)
        itens = (await db.execute(select(m.OcorrenciaCuidado.id, m.OcorrenciaCuidado.previsto_em,
                                         m.OcorrenciaCuidado.situacao, registrado).where(
            m.OcorrenciaCuidado.programacao_id == programacao.id, m.OcorrenciaCuidado.ilpi_id == ilpi_id))).all()
        _classificar(correcao, itens, alvos, ZoneInfo(programacao.timezone), novo, agora, rot._local_time)
        correcoes.append(correcao)
    return correcoes


async def planejar(db: AsyncSession, agora: datetime, ilpi_id: str | None = None) -> list[PlanoIlpi]:
    consulta = select(m.Instituicao).order_by(m.Instituicao.razao_social)
    if ilpi_id is not None:
        consulta = consulta.where(m.Instituicao.id == ilpi_id)
    planos = []
    for instituicao in (await db.scalars(consulta)).all():
        fuso = zona(instituicao.fuso_horario).key
        nomes = dict((await db.execute(select(m.Residente.id, m.Residente.nome).where(
            m.Residente.instituicao_id == instituicao.id))).all())
        plano = PlanoIlpi(instituicao.id, instituicao.nome_fantasia or instituicao.razao_social, fuso)
        plano.correcoes = [*await _planejar_medicacao(db, instituicao.id, fuso, agora, nomes),
                           *await _planejar_cuidado(db, instituicao.id, fuso, agora, nomes)]
        planos.append(plano)
    return planos


async def aplicar(db: AsyncSession, plano: PlanoIlpi, operador_email: str, motivo: str, agora: datetime) -> int:
    motivo = (motivo or "").strip()
    if not motivo:
        raise SystemExit("Informe --motivo: ele vai para cada item cancelado e para a auditoria.")
    operador = (await db.execute(select(m.User).join(
        m.UsuarioIlpiPerfil, m.UsuarioIlpiPerfil.usuario_id == m.User.id).where(
        func.lower(m.User.email) == operador_email.strip().lower(), m.UsuarioIlpiPerfil.ilpi_id == plano.ilpi_id,
        m.UsuarioIlpiPerfil.situacao == "ativo"))).scalars().first()
    if operador is None:
        raise SystemExit(f"Operador {operador_email} sem acesso ativo nesta ILPI.")
    contexto = SimpleNamespace(ilpi_id=plano.ilpi_id, user=SimpleNamespace(id=operador.id))
    for correcao in plano.correcoes:
        modulo = med if correcao.modulo == "medicacao" else rot
        modelo_prog = m.ProgramacaoMedicacao if correcao.modulo == "medicacao" else m.ProgramacaoCuidado
        modelo_item = m.DosePrevista if correcao.modulo == "medicacao" else m.OcorrenciaCuidado
        programacao = await db.get(modelo_prog, correcao.programacao_id, with_for_update=True)
        if programacao is None or programacao.situacao != "ativa" or programacao.timezone == plano.fuso:
            continue  # já corrigida por outra execução
        for item_id, _ in correcao.cancelar:
            item = await db.get(modelo_item, item_id)
            if item is None or item.situacao != "prevista":
                continue
            antes = modulo._data(item)
            item.situacao, item.cancelado_em, item.cancelado_por = "cancelada", agora, operador.id
            item.motivo_cancelamento = motivo
            await modulo._audit(db, item, contexto, None, "cancelar", antes)
        antes = modulo._data(programacao)
        programacao.timezone = plano.fuso
        if correcao.cobertura_ate is not None:
            programacao.cobertura_ate = correcao.cobertura_ate
        await db.flush()
        add_audit(db, acao=f"{programacao.__tablename__}.corrigir_fuso", entidade=programacao.__tablename__,
                  registro_id=programacao.id, usuario_id=operador.id, ilpi_id=plano.ilpi_id,
                  valores_anteriores=antes,
                  valores_posteriores={**modulo._data(programacao), "motivo": motivo, "origem": ORIGEM,
                                       "cancelados": len(correcao.cancelar), "gerados": len(correcao.gerar)})
        for instante in correcao.gerar:
            if correcao.modulo == "medicacao":
                novo = m.DosePrevista(ilpi_id=plano.ilpi_id, residente_id=programacao.residente_id,
                                      prescricao_id=programacao.prescricao_id, programacao_id=programacao.id,
                                      previsto_em=instante, situacao="prevista")
                acao = "prever"
            else:
                novo = m.OcorrenciaCuidado(ilpi_id=plano.ilpi_id, residente_id=programacao.residente_id,
                                           plano_id=programacao.plano_id, intervencao_id=programacao.intervencao_id,
                                           programacao_id=programacao.id, previsto_em=instante, situacao="prevista")
                acao = "materializar"
            db.add(novo)
            await modulo._audit(db, novo, contexto, None, acao)
    await db.commit()
    return len(plano.correcoes)


def relatorio(planos: list[PlanoIlpi]) -> str:
    linhas = []
    for plano in planos:
        fuso = ZoneInfo(plano.fuso)
        hora = lambda instante: med._utc(instante).astimezone(fuso).strftime("%d/%m %H:%M")  # noqa: E731
        linhas.append(f"ILPI {plano.nome} ({plano.ilpi_id}), fuso {plano.fuso}: "
                      f"{len(plano.correcoes)} programação(ões) a corrigir")
        for c in plano.correcoes:
            tipo = "Medicação" if c.modulo == "medicacao" else "Cuidado"
            linhas.append(f"  {tipo}: {c.residente} · {c.descricao} · horários {', '.join(c.horarios)} "
                          f"· gravado em {c.fuso_gravado}")
            linhas.append(f"    cancelar {len(c.cancelar)} previsto(s) sem registro: "
                          + (", ".join(hora(p) for _, p in c.cancelar) or "nenhum"))
            linhas.append(f"    gerar {len(c.gerar)} no horário certo: "
                          + (", ".join(hora(p) for p in c.gerar) or "nenhum"))
            if not c.gera_futuro:
                linhas.append("    (prescrição/PAIS fora de vigência: só o fuso é corrigido, nada é gerado)")
            if c.mantidos:
                linhas.append(f"    manter {c.mantidos} já no horário certo")
            if c.passados:
                linhas.append(f"    {c.passados} passado(s) sem registro ficam como histórico")
            if c.registrados_futuros:
                linhas.append("    ATENÇÃO, já registrados e mantidos (o horário corrigido deles não será gerado): "
                              + ", ".join(hora(p) for _, p in c.registrados_futuros))
    return "\n".join(linhas) or "Nenhuma ILPI encontrada."


async def _main(args) -> int:
    from ..infrastructure.database import SessionLocal

    agora = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        planos = await planejar(db, agora, args.ilpi_id)
        print(relatorio(planos))
        if not args.aplicar:
            print("Simulação: nada gravado.")
            return 0
        if not args.ilpi_id or not args.operador_email:
            print("--aplicar exige --ilpi-id e --operador-email.")
            return 2
        if not planos:
            print("ILPI não encontrada.")
            return 2
        total = await aplicar(db, planos[0], args.operador_email, args.motivo, agora)
        print(f"Corrigidas {total} programação(ões).")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Corrige o fuso de programações antigas (simulação por padrão).")
    parser.add_argument("--ilpi-id")
    parser.add_argument("--operador-email", help="Quem responde pela correção (fica na auditoria).")
    parser.add_argument("--motivo", default="", help="Motivo gravado em cada item cancelado e na auditoria.")
    parser.add_argument("--aplicar", action="store_true")
    raise SystemExit(asyncio.run(_main(parser.parse_args())))


if __name__ == "__main__":
    main()
