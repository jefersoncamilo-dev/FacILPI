"""Mensagens de validação (422) em português, para a tela (E3.4, D27/D29/D48).

O Pydantic gera ``msg`` em inglês ("Field required", "String should match
pattern '^...'") e prefixa "Value error, " nas mensagens dos validadores. O
handler do 422 troca só o ``msg`` de cada erro; ``type``, ``loc`` e ``ctx``
seguem iguais para quem os usa. Nada de regex, nome de campo técnico ou inglês.
"""
from __future__ import annotations

from typing import Any

PADRAO_HORARIO = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
PREFIXOS = ("Value error, ", "Assertion failed, ")

HORARIO_INVALIDO = "Horário inválido. Use horas e minutos entre 00:00 e 23:59 (ex.: 08:00)."
GENERICA = "Valor inválido. Confira o campo e tente de novo."

POR_TIPO: dict[str, str] = {
    "missing": "Preencha os campos obrigatórios.",
    "string_too_short": "Preencha este campo.",
    "string_too_long": "Texto maior que o permitido. Encurte e tente de novo.",
    "too_short": "Informe pelo menos um item.",
    "too_long": "Itens demais. Remova alguns e tente de novo.",
    "string_type": "Informe um texto.",
    "int_parsing": "Informe um número inteiro.",
    "int_type": "Informe um número inteiro.",
    "int_from_float": "Informe um número inteiro.",
    "float_parsing": "Informe um número.",
    "float_type": "Informe um número.",
    "decimal_parsing": "Informe um número.",
    "decimal_type": "Informe um número.",
    "finite_number": "Informe um número válido.",
    "bool_parsing": "Escolha sim ou não.",
    "bool_type": "Escolha sim ou não.",
    "date_parsing": "Data inválida. Use dia, mês e ano.",
    "date_from_datetime_parsing": "Data inválida. Use dia, mês e ano.",
    "date_type": "Data inválida. Use dia, mês e ano.",
    "datetime_parsing": "Data e hora inválidas.",
    "datetime_from_date_parsing": "Data e hora inválidas.",
    "datetime_type": "Data e hora inválidas.",
    "time_parsing": HORARIO_INVALIDO,
    "time_type": HORARIO_INVALIDO,
    "uuid_parsing": "Item não encontrado. Recarregue a tela e tente de novo.",
    "uuid_type": "Item não encontrado. Recarregue a tela e tente de novo.",
    "literal_error": "Escolha uma das opções da lista.",
    "enum": "Escolha uma das opções da lista.",
    "json_invalid": "Não foi possível ler os dados enviados. Recarregue a tela e tente de novo.",
    "extra_forbidden": "Há um dado que esta tela não aceita. Recarregue a tela e tente de novo.",
    "model_attributes_type": "Dados incompletos. Recarregue a tela e tente de novo.",
    "model_type": "Dados incompletos. Recarregue a tela e tente de novo.",
    "dict_type": "Dados incompletos. Recarregue a tela e tente de novo.",
    "list_type": "Informe uma lista de itens.",
    "value_error": GENERICA,
}


def _limite(tipo: str, ctx: dict[str, Any]) -> str | None:
    if tipo in ("greater_than", "greater_than_equal", "less_than", "less_than_equal"):
        chave = {"greater_than": "gt", "greater_than_equal": "ge", "less_than": "lt", "less_than_equal": "le"}[tipo]
        valor = ctx.get(chave)
        texto = {"gt": "maior que", "ge": "no mínimo", "lt": "menor que", "le": "no máximo"}[chave]
        return f"O valor deve ser {texto} {valor}." if valor is not None else GENERICA
    return None


def traduzir(erro: dict[str, Any]) -> str:
    """Mensagem em português de um item de ``RequestValidationError.errors()``."""
    tipo = str(erro.get("type") or "")
    msg = str(erro.get("msg") or "")
    ctx = erro.get("ctx") or {}

    # Mensagem escrita por nós num validador: só tira o prefixo do Pydantic.
    if tipo in ("value_error", "assertion_error"):
        for prefixo in PREFIXOS:
            if msg.startswith(prefixo):
                return msg[len(prefixo):]
        return msg or GENERICA
    # Erros próprios (PydanticCustomError) já vêm em português.
    if tipo not in POR_TIPO and not tipo.startswith(("string_", "greater_", "less_", "multiple_", "decimal_")):
        return msg or GENERICA

    if tipo == "string_pattern_mismatch":
        return HORARIO_INVALIDO if ctx.get("pattern") == PADRAO_HORARIO else "Formato inválido. Confira o que foi digitado."
    if tipo in ("decimal_max_digits", "decimal_max_places", "decimal_whole_digits"):
        return "Número com dígitos demais. Confira o valor."
    if tipo == "multiple_of":
        return GENERICA
    return _limite(tipo, ctx) or POR_TIPO.get(tipo, GENERICA)


def em_portugues(erros: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**erro, "msg": traduzir(erro)} for erro in erros]
