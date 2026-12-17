"""Base de tempo única do backend (pós-QA E1.1, #371).

Instantes (quando algo aconteceu) ficam em UTC no banco. Horários de agenda
(dose às 08:00, banho às 09:00) são hora local da ILPI e são interpretados no
fuso da ILPI, lido de um único ponto: ``Instituicao.fuso_horario``.

Decisão P1 pendente (fuso único ou por ILPI): até lá vale o padrão
``America/Sao_Paulo`` quando a ILPI não tem fuso válido. O fuso do navegador
ou do processo nunca decide a hora clínica.
"""
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import event, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m

FUSO_PADRAO = "America/Sao_Paulo"


def zona(nome: str | None) -> ZoneInfo:
    """ZoneInfo do nome IANA; nome vazio ou inválido cai no padrão."""
    try:
        return ZoneInfo(nome or FUSO_PADRAO)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(FUSO_PADRAO)


async def fuso_da_ilpi(db: AsyncSession, ilpi_id: str) -> ZoneInfo:
    """Fuso oficial da ILPI da sessão (ponto único de leitura)."""
    instituicao = await db.get(m.Instituicao, ilpi_id)
    return zona(instituicao.fuso_horario if instituicao else None)


def agora_local(fuso: ZoneInfo, agora: datetime) -> datetime:
    """Instante ``agora`` (aware) expresso na hora local da ILPI."""
    return agora.astimezone(fuso)


class FusoDivergenteError(ValueError):
    """Programação com fuso diferente do da ILPI (revalidação 16/12)."""


def _trava_fuso_programacao(mapper, connection, target):
    """Nenhuma programação grava fuso diferente do da ILPI.

    Antes do E1.1 (#371) a ativação gravava o fuso do navegador (``UTC``), e a
    geração seguiu usando esse fuso: dose das 08:00 nascia 05:00 em Brasília.
    A API já grava o fuso da ILPI; esta trava cobre qualquer outro caminho
    (script, carga, cópia). Vale na criação e quando o fuso muda; atualizar
    outra coluna de uma programação antiga não dispara a trava, para a geração
    diária seguir até a correção (``src.scripts.corrigir_fuso_programacoes``).
    """
    if inspect(target).persistent and not inspect(target).attrs.timezone.history.has_changes():
        return
    fuso = connection.execute(
        select(m.Instituicao.fuso_horario).where(m.Instituicao.id == target.ilpi_id)).scalar()
    esperado = zona(fuso).key
    if target.timezone != esperado:
        raise FusoDivergenteError(
            f"Programação com fuso {target.timezone!r}; o fuso da ILPI é {esperado!r}.")


for _modelo in (m.ProgramacaoMedicacao, m.ProgramacaoCuidado):
    event.listen(_modelo, "before_insert", _trava_fuso_programacao)
    event.listen(_modelo, "before_update", _trava_fuso_programacao)
