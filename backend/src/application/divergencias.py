"""Divergências no registro de dose e de cuidado (pós-QA E1.3/E1.4, #372).

Regra única para os dois módulos. Um registro divergente não é recusado em
silêncio nem aceito sem aviso: a API devolve 409 ``REGISTRO_DIVERGENTE`` com a
lista do que diverge, e o registro só entra com uma justificativa, que fica
gravada nele (``divergencias`` + ``justificativa_divergencia``) e na auditoria.

- Quantidade diferente da prescrita: alerta com justificativa (P4, padrão).
- Fora da janela de tolerância configurada na ILPI: alerta com justificativa.
  A janela é parâmetro sem valor padrão (P5): não configurada, não há checagem.
- Item de um dia local futuro não pode ser registrado como feito hoje: bloqueio
  (E1.4), independente de P5.

Dose dentro da janela e na quantidade prescrita segue com um clique.
"""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from src.infrastructure import models as m

CODIGO = "REGISTRO_DIVERGENTE"
CODIGO_OUTRO_DIA = "REGISTRO_OUTRO_DIA"


def _hhmm(instante: datetime, fuso: ZoneInfo) -> str:
    return instante.astimezone(fuso).strftime("%H:%M")


async def janela(db, ilpi_id: str, tipo: str) -> tuple[int | None, int | None]:
    """Janela (antes, depois) em minutos de ``parametros_ilpi``; ``tipo`` = "dose" | "cuidado"."""
    p = await db.get(m.ParametrosIlpi, ilpi_id)
    if p is None:
        return None, None
    return getattr(p, f"janela_{tipo}_antes_min"), getattr(p, f"janela_{tipo}_depois_min")


def quantidade_prescrita(dose: str | None) -> Decimal | None:
    """Dose da prescrição como número ("1", "0,5"); None se não for numérica."""
    if not dose:
        return None
    try:
        valor = Decimal(dose.strip().replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None
    return valor if valor > 0 else None


def de_quantidade(prescrita: Decimal | None, realizada: Decimal | None, unidade: str | None) -> list[dict]:
    if prescrita is None or realizada is None or Decimal(realizada) == prescrita:
        return []
    u = f" {unidade}" if unidade else ""
    return [{"chave": "quantidade",
             "texto": f"Quantidade {Decimal(realizada).normalize():f}{u} diferente da prescrita ({prescrita.normalize():f}{u})."}]


def de_janela(previsto: datetime, ocorrido: datetime, antes_min: int | None, depois_min: int | None,
              fuso: ZoneInfo) -> list[dict]:
    """Fora da janela configurada; lado sem valor configurado não é checado."""
    itens = []
    if antes_min is not None and ocorrido < previsto - timedelta(minutes=antes_min):
        itens.append({"chave": "antecipada",
                      "texto": f"Registro às {_hhmm(ocorrido, fuso)}, antes da janela do horário previsto ({_hhmm(previsto, fuso)})."})
    if depois_min is not None and ocorrido > previsto + timedelta(minutes=depois_min):
        itens.append({"chave": "atrasada",
                      "texto": f"Registro às {_hhmm(ocorrido, fuso)}, depois da janela do horário previsto ({_hhmm(previsto, fuso)})."})
    return itens


def bloquear_outro_dia(previsto: datetime, ocorrido: datetime, fuso: ZoneInfo) -> None:
    """Item previsto para um dia local posterior ao do registro: recusa (E1.4)."""
    if previsto.astimezone(fuso).date() > ocorrido.astimezone(fuso).date():
        raise HTTPException(status_code=409, detail={
            "code": CODIGO_OUTRO_DIA,
            "message": f"Este item é do dia {previsto.astimezone(fuso).strftime('%d/%m')} e não pode ser registrado como feito hoje."})


def exigir_justificativa(itens: list[dict], justificativa: str | None) -> tuple[list[str] | None, str | None]:
    """Sem divergência: (None, None). Com divergência e sem justificativa: 409."""
    if not itens:
        return None, None
    texto = (justificativa or "").strip()
    if not texto:
        raise HTTPException(status_code=409, detail={
            "code": CODIGO, "message": "Confira antes de registrar: informe a justificativa.", "divergencias": itens})
    return [i["chave"] for i in itens], texto
