"""Carga inicial explícita de vínculos médico-residente (#383 / decisão do PO de 12/12).

Uso (contra o banco de ``DATABASE_URL``; os guards de banco continuam valendo):

    python -m src.scripts.vinculos_medicos --ilpi-id <ILPI> --operador-email <gestor@...> \\
        --par medica@ilpi.com:<RESIDENTE_ID> [--par ...] [--de-prescricoes] [--aplicar]

- Sem ``--aplicar`` só mostra o plano (simulação); nada é gravado.
- ``--par``: vínculo explícito, pelo e-mail do médico e o id da residente.
- ``--de-prescricoes``: propõe o vínculo de cada médico com as residentes para
  quem ele tem prescrição ativa (autor ou quem ativou), na mesma ILPI.
- Idempotente: vínculo ativo já existente é mantido, nunca duplicado.
- Cada vínculo criado vai para a auditoria como ``vinculo_medico.criar`` em nome
  do operador, com ``origem = carga_inicial``.
- O relatório lista as residentes ativas que ficam SEM médico vinculado (as
  que servem ao teste de bloqueio do QA).
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..application.audit import add_audit
from ..application.vinculo_medico import _medicos_da_ilpi
from ..infrastructure import models as m


@dataclass
class PlanoDeCarga:
    criar: list[tuple[str, str]] = field(default_factory=list)      # (funcionario_id, residente_id)
    existentes: list[tuple[str, str]] = field(default_factory=list)
    erros: list[str] = field(default_factory=list)
    sem_medico: list[str] = field(default_factory=list)            # nomes das residentes ativas sem vínculo
    medicos: dict[str, str] = field(default_factory=dict)
    residentes: dict[str, str] = field(default_factory=dict)


async def planejar(db: AsyncSession, ilpi_id: str, pares: list[str], de_prescricoes: bool) -> PlanoDeCarga:
    plano = PlanoDeCarga()
    plano.medicos = await _medicos_da_ilpi(db, ilpi_id)
    plano.residentes = dict((await db.execute(select(m.Residente.id, m.Residente.nome).where(
        m.Residente.instituicao_id == ilpi_id))).all())
    desejados: list[tuple[str, str]] = []

    for par in pares:
        email, _, residente_id = par.partition(":")
        if not email or not residente_id:
            plano.erros.append(f"par inválido (use email:residente_id): {par}")
            continue
        funcionario_id = (await db.execute(select(m.Funcionario.id).join(
            m.User, m.User.id == m.Funcionario.usuario_id).where(
            m.Funcionario.ilpi_id == ilpi_id, func.lower(m.User.email) == email.strip().lower()))).scalar()
        if funcionario_id not in plano.medicos:
            plano.erros.append(f"{email}: não é funcionário ativo com o perfil Médico nesta ILPI")
            continue
        if residente_id not in plano.residentes:
            plano.erros.append(f"{residente_id}: residente não encontrada nesta ILPI")
            continue
        desejados.append((funcionario_id, residente_id))

    if de_prescricoes:
        funcionario_do_usuario = dict((await db.execute(select(m.Funcionario.usuario_id, m.Funcionario.id).where(
            m.Funcionario.ilpi_id == ilpi_id, m.Funcionario.id.in_(list(plano.medicos) or [""])))).all())
        for autor, ativou, residente_id in (await db.execute(select(
                m.Prescricao.autor_id, m.Prescricao.ativado_por, m.Prescricao.residente_id).where(
                m.Prescricao.ilpi_id == ilpi_id, m.Prescricao.situacao == "ativa"))).all():
            for usuario_id in {autor, ativou} - {None}:
                if usuario_id in funcionario_do_usuario:
                    desejados.append((funcionario_do_usuario[usuario_id], residente_id))

    ativos = set((await db.execute(select(m.ResidenteMedico.funcionario_id, m.ResidenteMedico.residente_id).where(
        m.ResidenteMedico.ilpi_id == ilpi_id, m.ResidenteMedico.situacao == "ativo"))).all())
    for par in dict.fromkeys(desejados):
        (plano.existentes if par in ativos else plano.criar).append(par)

    com_medico = {r for _, r in ativos} | {r for _, r in plano.criar}
    plano.sem_medico = sorted(nome for rid, nome in (await db.execute(select(m.Residente.id, m.Residente.nome).where(
        m.Residente.instituicao_id == ilpi_id, func.lower(m.Residente.situacao) == "ativo"))).all()
        if rid not in com_medico)
    return plano


async def aplicar(db: AsyncSession, ilpi_id: str, operador_email: str, plano: PlanoDeCarga) -> int:
    operador = (await db.execute(select(m.User).join(
        m.UsuarioIlpiPerfil, m.UsuarioIlpiPerfil.usuario_id == m.User.id).where(
        func.lower(m.User.email) == operador_email.strip().lower(), m.UsuarioIlpiPerfil.ilpi_id == ilpi_id,
        m.UsuarioIlpiPerfil.situacao == "ativo"))).scalars().first()
    if operador is None:
        raise SystemExit(f"Operador {operador_email} sem acesso ativo nesta ILPI.")
    agora = datetime.now(timezone.utc)
    for funcionario_id, residente_id in plano.criar:
        obj = m.ResidenteMedico(ilpi_id=ilpi_id, residente_id=residente_id, funcionario_id=funcionario_id,
                                situacao="ativo", criado_por=operador.id, criado_em=agora)
        db.add(obj)
        await db.flush()
        add_audit(db, acao="vinculo_medico.criar", entidade="residente_medicos", registro_id=obj.id,
                  usuario_id=operador.id, ilpi_id=ilpi_id,
                  valores_posteriores={"residente_id": residente_id, "medico": plano.medicos[funcionario_id],
                                       "funcionario_id": funcionario_id, "origem": "carga_inicial"})
    await db.commit()
    return len(plano.criar)


def relatorio(plano: PlanoDeCarga) -> str:
    nome = lambda f, r: f"{plano.medicos.get(f, f)} -> {plano.residentes.get(r, r)}"  # noqa: E731
    linhas = [f"Criar ({len(plano.criar)}):", *(f"  + {nome(f, r)}" for f, r in plano.criar),
              f"Já existentes ({len(plano.existentes)}):", *(f"  = {nome(f, r)}" for f, r in plano.existentes),
              f"Residentes ativas sem médico vinculado ({len(plano.sem_medico)}):",
              *(f"  - {n}" for n in plano.sem_medico)]
    if plano.erros:
        linhas += [f"Erros ({len(plano.erros)}):", *(f"  ! {e}" for e in plano.erros)]
    return "\n".join(linhas)


async def _main(args) -> int:
    from ..infrastructure.database import SessionLocal

    async with SessionLocal() as db:
        plano = await planejar(db, args.ilpi_id, args.par, args.de_prescricoes)
        print(relatorio(plano))
        if plano.erros:
            print("Nada gravado: corrija os erros acima.")
            return 2
        if not args.aplicar:
            print("Simulação: nada gravado. Rode de novo com --aplicar.")
            return 0
        print(f"Gravados {await aplicar(db, args.ilpi_id, args.operador_email, plano)} vínculo(s).")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Carga inicial de vínculos médico-residente.")
    parser.add_argument("--ilpi-id", required=True)
    parser.add_argument("--operador-email", required=True, help="Quem responde pela carga (fica na auditoria).")
    parser.add_argument("--par", action="append", default=[], help="email_do_medico:residente_id (repetível)")
    parser.add_argument("--de-prescricoes", action="store_true")
    parser.add_argument("--aplicar", action="store_true")
    raise SystemExit(asyncio.run(_main(parser.parse_args())))


if __name__ == "__main__":
    main()
