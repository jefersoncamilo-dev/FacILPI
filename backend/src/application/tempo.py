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
