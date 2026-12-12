"""Faixas de sinais vitais por ILPI (pós-QA E1.6, #373).

Duas faixas por sinal, guardadas como configuração da ILPI
(``parametros_ilpi.limites_sinais_vitais``, migration 049), nunca como número
no código:

- faixa possível (``minimo_possivel``/``maximo_possivel``): fora dela o valor é
  recusado com mensagem clara (como a SpO2 acima de 100 já é);
- faixa de alerta (``alerta_abaixo_de``/``alerta_acima_de``): o valor é aceito,
  destacado no cartão, vira alerta na Central e entra na Passagem.

Os números são a decisão P6 (preenchidos pela RT/PO). Sem configuração, nada é
bloqueado nem alertado além do que já existia. ``pa_invertida`` diz se PA com
sistólica menor ou igual à diastólica é recusada ("bloquear") ou só avisada.
"""
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure import models as m

# Sinais com faixa configurável: campo -> (rótulo, unidade). Peso não tem faixa clínica.
SINAIS: dict[str, tuple[str, str]] = {
    "temperatura": ("Temperatura", "°C"),
    "pressao_sistolica": ("PA sistólica", "mmHg"),
    "pressao_diastolica": ("PA diastólica", "mmHg"),
    "frequencia_cardiaca": ("Frequência cardíaca", "bpm"),
    "frequencia_respiratoria": ("Frequência respiratória", "irpm"),
    "saturacao": ("Saturação", "%"),
    "glicemia": ("Glicemia", "mg/dL"),
}

CODIGO_IMPOSSIVEL = "SINAL_VITAL_IMPOSSIVEL"


class FaixaSinal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimo_possivel: Optional[float] = Field(None, allow_inf_nan=False)
    maximo_possivel: Optional[float] = Field(None, allow_inf_nan=False)
    alerta_abaixo_de: Optional[float] = Field(None, allow_inf_nan=False)
    alerta_acima_de: Optional[float] = Field(None, allow_inf_nan=False)

    @model_validator(mode="after")
    def coerente(self):
        def menor(a, b, texto):
            if a is not None and b is not None and a > b:
                raise ValueError(texto)
        menor(self.minimo_possivel, self.maximo_possivel, "Mínimo possível maior que o máximo possível")
        menor(self.alerta_abaixo_de, self.alerta_acima_de, "Alerta abaixo de maior que alerta acima de")
        menor(self.minimo_possivel, self.alerta_abaixo_de, "Alerta abaixo de fora da faixa possível")
        menor(self.alerta_acima_de, self.maximo_possivel, "Alerta acima de fora da faixa possível")
        return self


class LimitesSinais(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temperatura: Optional[FaixaSinal] = None
    pressao_sistolica: Optional[FaixaSinal] = None
    pressao_diastolica: Optional[FaixaSinal] = None
    frequencia_cardiaca: Optional[FaixaSinal] = None
    frequencia_respiratoria: Optional[FaixaSinal] = None
    saturacao: Optional[FaixaSinal] = None
    glicemia: Optional[FaixaSinal] = None
    pa_invertida: Optional[Literal["bloquear", "avisar"]] = None


def ler(bruto) -> LimitesSinais:
    """Configuração gravada; inválida ou ausente vale como "sem limites"."""
    try:
        return LimitesSinais.model_validate(bruto or {})
    except ValueError:
        return LimitesSinais()


async def da_ilpi(db: AsyncSession, ilpi_id: str) -> LimitesSinais:
    params = await db.get(m.ParametrosIlpi, ilpi_id)
    return ler(params.limites_sinais_vitais if params is not None else None)


def configurado(limites: LimitesSinais) -> bool:
    return any(getattr(limites, campo) is not None for campo in SINAIS) or limites.pa_invertida is not None


def _num(valor: float) -> str:
    return f"{valor:g}".replace(".", ",")


def _valor(dados, campo):
    return dados.get(campo) if isinstance(dados, dict) else getattr(dados, campo, None)


def validar_possivel(dados, limites: LimitesSinais) -> None:
    """Recusa (422) valor fora da faixa possível e, se configurado, PA invertida."""
    erros = []
    for campo, (rotulo, unidade) in SINAIS.items():
        valor, faixa = _valor(dados, campo), getattr(limites, campo)
        if valor is None or faixa is None:
            continue
        lo, hi = faixa.minimo_possivel, faixa.maximo_possivel
        if (lo is not None and valor < lo) or (hi is not None and valor > hi):
            intervalo = f"entre {_num(lo)} e {_num(hi)}" if lo is not None and hi is not None else (
                f"a partir de {_num(lo)}" if lo is not None else f"até {_num(hi)}")
            erros.append(f"{rotulo} {_num(valor)} {unidade} não é um valor possível (aceito {intervalo} {unidade}).")
    sis, dia = _valor(dados, "pressao_sistolica"), _valor(dados, "pressao_diastolica")
    if limites.pa_invertida == "bloquear" and sis is not None and dia is not None and sis <= dia:
        erros.append(f"PA {sis}x{dia}: a sistólica precisa ser maior que a diastólica. Confira a ordem dos valores.")
    if erros:
        raise HTTPException(status_code=422, detail={"code": CODIGO_IMPOSSIVEL, "message": " ".join(erros), "erros": erros})


def fora_da_faixa(dados, limites: LimitesSinais) -> list[dict]:
    """Valores na faixa de alerta: [{campo, texto}]. Vazio sem configuração."""
    itens = []
    for campo, (rotulo, unidade) in SINAIS.items():
        valor, faixa = _valor(dados, campo), getattr(limites, campo)
        if valor is None or faixa is None:
            continue
        if faixa.alerta_abaixo_de is not None and valor < faixa.alerta_abaixo_de:
            itens.append({"campo": campo, "texto": f"{rotulo} {_num(valor)} {unidade} (abaixo de {_num(faixa.alerta_abaixo_de)})"})
        elif faixa.alerta_acima_de is not None and valor > faixa.alerta_acima_de:
            itens.append({"campo": campo, "texto": f"{rotulo} {_num(valor)} {unidade} (acima de {_num(faixa.alerta_acima_de)})"})
    return itens
