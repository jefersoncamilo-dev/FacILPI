"""Sprint 6 (S6.1, #464): campos rápidos da execução, por tipo de cuidado.

O tipo vem da intervenção do PAIS (``pais_intervencoes.tipo_cuidado``), lido pelo
servidor pela ocorrência; o cliente nunca informa o tipo. Todos os campos são
opcionais e descritivos, em lista fixa (D1, D3): nenhum define faixa clínica nem
classifica o registro como normal ou anormal. Volume hídrico não entra aqui:
mora só no balanço hídrico (D8). ``percentual_consumido`` segue coluna (D2).

O JSON gravado leva o próprio tipo (``{"tipo": "troca_fralda", ...}``), para que
o registro continue legível mesmo que a intervenção mude de tipo depois.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError, model_validator

TIPOS_CUIDADO = ("banho", "troca_fralda", "mudanca_decubito", "alimentacao", "controle_hidrico", "outro")


class _Detalhes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DetalhesFralda(_Detalhes):
    diurese: Optional[StrictBool] = None
    volume_urina: Optional[Literal["pouco", "moderado", "muito"]] = None
    aspecto_urina: Optional[Literal["clara", "concentrada", "avermelhada", "outro"]] = None
    evacuacao: Optional[StrictBool] = None
    aspecto_fezes: Optional[Literal["formadas", "pastosas", "liquidas", "endurecidas"]] = None

    @model_validator(mode="after")
    def coerente(self):
        if self.diurese is False and (self.volume_urina or self.aspecto_urina):
            raise ValueError("Sem diurese não há volume nem aspecto da urina")
        if self.evacuacao is False and self.aspecto_fezes:
            raise ValueError("Sem evacuação não há aspecto das fezes")
        return self


class DetalhesDecubito(_Detalhes):
    posicao: Optional[Literal["dorsal", "lateral_direito", "lateral_esquerdo", "sentado", "ventral"]] = None


class DetalhesBanho(_Detalhes):
    modalidade: Optional[Literal["chuveiro", "leito", "assistido"]] = None


MODELOS: dict[str, type[_Detalhes]] = {
    "troca_fralda": DetalhesFralda,
    "mudanca_decubito": DetalhesDecubito,
    "banho": DetalhesBanho,
}


class DetalhesInvalidos(ValueError):
    pass


def validar(tipo: Optional[str], detalhes: Optional[dict]) -> Optional[dict]:
    """Detalhes normalizados (com o tipo) ou ``None``; ``DetalhesInvalidos`` com a mensagem."""
    if detalhes is None:
        return None
    modelo = MODELOS.get(tipo or "")
    if modelo is None:
        raise DetalhesInvalidos("Este cuidado não tem campos rápidos; use a observação")
    try:
        dados = modelo.model_validate(detalhes).model_dump(exclude_none=True)
    except ValidationError as erro:
        primeiro = erro.errors()[0]
        campo = ".".join(str(p) for p in primeiro.get("loc", ()))
        if primeiro.get("type") == "extra_forbidden":
            raise DetalhesInvalidos(f"Campo que não pertence a este cuidado: {campo}") from None
        if primeiro.get("type") == "value_error":
            raise DetalhesInvalidos(str(primeiro.get("ctx", {}).get("error", primeiro["msg"]))) from None
        raise DetalhesInvalidos(f"Escolha um valor da lista em {campo}") from None
    return {"tipo": tipo, **dados} if dados else None


ROTULOS = {
    "volume_urina": {"pouco": "pouca urina", "moderado": "urina moderada", "muito": "muita urina"},
    "aspecto_urina": {"clara": "urina clara", "concentrada": "urina concentrada", "avermelhada": "urina avermelhada",
                      "outro": "urina com outro aspecto"},
    "aspecto_fezes": {"formadas": "fezes formadas", "pastosas": "fezes pastosas", "liquidas": "fezes líquidas",
                      "endurecidas": "fezes endurecidas"},
    "posicao": {"dorsal": "posição dorsal", "lateral_direito": "lateral direito", "lateral_esquerdo": "lateral esquerdo",
                "sentado": "sentado ou semi-sentado", "ventral": "posição ventral"},
    "modalidade": {"chuveiro": "no chuveiro", "leito": "no leito", "assistido": "assistido"},
}


def resumo(detalhes: Optional[dict]) -> list[str]:
    """Partes legíveis para a Linha do tempo: ['com diurese', 'urina clara', 'sem evacuação']."""
    if not detalhes:
        return []
    partes: list[str] = []
    for campo in ("diurese", "volume_urina", "aspecto_urina", "evacuacao", "aspecto_fezes", "posicao", "modalidade"):
        valor = detalhes.get(campo)
        if valor is None:
            continue
        if campo == "diurese":
            partes.append("com diurese" if valor else "sem diurese")
        elif campo == "evacuacao":
            partes.append("com evacuação" if valor else "sem evacuação")
        else:
            partes.append(ROTULOS[campo].get(valor, str(valor)))
    return partes
