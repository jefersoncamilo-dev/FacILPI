"""#385 (pós-QA E2.6, D4): conselho exigido pela profissão.

A profissão descreve a pessoa e nunca concede permissão (AGENTS.md); aqui ela
só decide qual conselho o cadastro exige. A comparação ignora acento, caixa e
gênero ("Enfermeira" e "Enfermeiro" pedem COREN), o que corrige o caso em que
só o nome exato pedia o conselho.
"""
from __future__ import annotations

import unicodedata

# Lista oferecida na ficha (rótulo, conselho exigido). A ordem é a da tela.
PROFISSOES: list[tuple[str, str | None]] = [
    ("Cuidador(a)", None),
    ("Técnico(a) de enfermagem", "COREN"),
    ("Auxiliar de enfermagem", "COREN"),
    ("Enfermeiro(a)", "COREN"),
    ("Médico(a)", "CRM"),
    ("Fisioterapeuta", "CREFITO"),
    ("Terapeuta ocupacional", "CREFITO"),
    ("Nutricionista", "CRN"),
    ("Psicólogo(a)", "CRP"),
    ("Assistente social", "CRESS"),
    ("Fonoaudiólogo(a)", "CRFa"),
    ("Farmacêutico(a)", "CRF"),
    ("Administrativo", None),
    ("Outra", None),
]

# Radicais sem acento: cobrem masculino, feminino e o "(a)" da lista.
_RADICAIS: list[tuple[str, str]] = [
    ("enferm", "COREN"),
    ("tecnico de enfermagem", "COREN"),
    ("tecnica de enfermagem", "COREN"),
    ("auxiliar de enfermagem", "COREN"),
    ("medic", "CRM"),
    ("fisioterapeut", "CREFITO"),
    ("terapeuta ocupacional", "CREFITO"),
    ("nutricionist", "CRN"),
    ("psicolog", "CRP"),
    ("assistente social", "CRESS"),
    ("fonoaudiolog", "CRFa"),
    ("farmaceutic", "CRF"),
]


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def conselho_da_profissao(profissao: str | None) -> str | None:
    """Conselho exigido pela profissão; None quando não é regulamentada (ou é desconhecida)."""
    nome = _normalizar(profissao or "")
    if not nome:
        return None
    for radical, conselho in _RADICAIS:
        if nome.startswith(radical) or f" {radical}" in f" {nome}":
            return conselho
    return None
