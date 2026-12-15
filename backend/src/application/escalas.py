"""Sprint 2 (#354): catalogo versionado das escalas com escore calculado.

D1: primeira leva com Katz, Lawton, Braden e Morse. MEEM e MNA ficam fora
(licenca); GDS e Tinetti ficam para depois.
D2: o catalogo fica no codigo. Cada instrumento tem ``codigo`` e ``versao``; a
avaliacao grava os dois. Mudou a tabela ou a faixa? Nova ``versao``: as
avaliacoes antigas continuam com a versao em que foram feitas.
D3: para escala do catalogo, o cliente envia so as respostas (item -> opcao);
pontuacao e classificacao sao calculadas aqui.
D5: ``tipo``/``instrumento`` canonicos, no padrao ja gravado na homologacao
(consulta de 08/12/2026: ``tipo`` e a categoria, como "Funcional" ou "Risco de
queda", e ``instrumento`` e a escala, como "Katz" ou "Morse"). O nome antigo
(texto livre) e ligado ao instrumento na comparacao (admissao, alertas), sem
reescrever o historico. ``nome`` e o titulo completo, so para exibicao.

ATENCAO: pontos e faixas abaixo precisam de conferencia do Responsavel Tecnico
antes de entrar em producao. Erro aqui vira classificacao errada com aparencia
de oficial.

Nenhuma regra clinica automatica nasce daqui: a classificacao e informativa e o
grau de dependencia continua confirmado por uma pessoa (D6).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any


def _opcoes(*pares: tuple[str, str, int]) -> list[dict[str, Any]]:
    return [{"codigo": c, "texto": t, "pontos": p} for c, t, p in pares]


_INDEPENDENTE_DEPENDENTE = (("independente", "Independente", 1), ("dependente", "Dependente", 0))
_LAWTON = (("sem_ajuda", "Sem ajuda", 3), ("com_ajuda", "Com ajuda parcial", 2), ("nao_consegue", "Não consegue", 1))

CATALOGO: dict[str, dict[str, Any]] = {
    "katz": {
        "codigo": "katz",
        "versao": "1",
        "tipo": "Funcional",
        "instrumento": "Katz",
        "nome": "Índice de Katz (AVD)",
        "descricao": "Atividades básicas da vida diária. Um ponto por atividade feita sem ajuda.",
        "itens": [
            {"codigo": "banho", "texto": "Banho", "opcoes": _opcoes(*_INDEPENDENTE_DEPENDENTE)},
            {"codigo": "vestir", "texto": "Vestir-se", "opcoes": _opcoes(*_INDEPENDENTE_DEPENDENTE)},
            {"codigo": "higiene", "texto": "Uso do banheiro (higiene pessoal)", "opcoes": _opcoes(*_INDEPENDENTE_DEPENDENTE)},
            {"codigo": "transferencia", "texto": "Transferência (cama, cadeira)", "opcoes": _opcoes(*_INDEPENDENTE_DEPENDENTE)},
            {"codigo": "continencia", "texto": "Continência (urina e fezes)", "opcoes": _opcoes(*_INDEPENDENTE_DEPENDENTE)},
            {"codigo": "alimentacao", "texto": "Alimentação", "opcoes": _opcoes(*_INDEPENDENTE_DEPENDENTE)},
        ],
        "faixas": [
            {"min": 0, "max": 2, "classificacao": "Dependência importante"},
            {"min": 3, "max": 4, "classificacao": "Dependência parcial"},
            {"min": 5, "max": 6, "classificacao": "Independente"},
        ],
    },
    "lawton": {
        "codigo": "lawton",
        "versao": "1",
        "tipo": "Funcional",
        "instrumento": "Lawton",
        "nome": "Escala de Lawton e Brody (AIVD)",
        "descricao": "Atividades instrumentais da vida diária. De 1 (não consegue) a 3 (sem ajuda) por atividade.",
        "itens": [
            {"codigo": "telefone", "texto": "Usar o telefone", "opcoes": _opcoes(*_LAWTON)},
            {"codigo": "transporte", "texto": "Ir a locais distantes (transporte)", "opcoes": _opcoes(*_LAWTON)},
            {"codigo": "compras", "texto": "Fazer compras", "opcoes": _opcoes(*_LAWTON)},
            {"codigo": "refeicoes", "texto": "Preparar as próprias refeições", "opcoes": _opcoes(*_LAWTON)},
            {"codigo": "trabalho_domestico", "texto": "Arrumar a casa", "opcoes": _opcoes(*_LAWTON)},
            {"codigo": "medicamentos", "texto": "Tomar os próprios remédios", "opcoes": _opcoes(*_LAWTON)},
            {"codigo": "dinheiro", "texto": "Cuidar do próprio dinheiro", "opcoes": _opcoes(*_LAWTON)},
        ],
        "faixas": [
            {"min": 7, "max": 7, "classificacao": "Dependência total"},
            {"min": 8, "max": 20, "classificacao": "Dependência parcial"},
            {"min": 21, "max": 21, "classificacao": "Independente"},
        ],
    },
    "braden": {
        "codigo": "braden",
        "versao": "1",
        "tipo": "Risco de lesão por pressão",
        "instrumento": "Braden",
        "nome": "Escala de Braden",
        "descricao": "Risco de lesão por pressão. Quanto menor a pontuação, maior o risco.",
        "itens": [
            {"codigo": "percepcao_sensorial", "texto": "Percepção sensorial", "opcoes": _opcoes(
                ("totalmente_limitado", "Totalmente limitado", 1), ("muito_limitado", "Muito limitado", 2),
                ("levemente_limitado", "Levemente limitado", 3), ("nenhuma_limitacao", "Nenhuma limitação", 4))},
            {"codigo": "umidade", "texto": "Umidade", "opcoes": _opcoes(
                ("completamente_molhada", "Completamente molhada", 1), ("muito_molhada", "Muito molhada", 2),
                ("ocasionalmente_molhada", "Ocasionalmente molhada", 3), ("raramente_molhada", "Raramente molhada", 4))},
            {"codigo": "atividade", "texto": "Atividade", "opcoes": _opcoes(
                ("acamado", "Acamado", 1), ("confinado_cadeira", "Confinado à cadeira", 2),
                ("anda_ocasionalmente", "Anda ocasionalmente", 3), ("anda_frequentemente", "Anda frequentemente", 4))},
            {"codigo": "mobilidade", "texto": "Mobilidade", "opcoes": _opcoes(
                ("totalmente_imovel", "Totalmente imóvel", 1), ("bastante_limitado", "Bastante limitado", 2),
                ("levemente_limitado", "Levemente limitado", 3), ("nao_apresenta_limitacoes", "Não apresenta limitações", 4))},
            {"codigo": "nutricao", "texto": "Nutrição", "opcoes": _opcoes(
                ("muito_pobre", "Muito pobre", 1), ("provavelmente_inadequada", "Provavelmente inadequada", 2),
                ("adequada", "Adequada", 3), ("excelente", "Excelente", 4))},
            {"codigo": "friccao_cisalhamento", "texto": "Fricção e cisalhamento", "opcoes": _opcoes(
                ("problema", "Problema", 1), ("problema_potencial", "Problema em potencial", 2),
                ("nenhum_problema", "Nenhum problema aparente", 3))},
        ],
        "faixas": [
            {"min": 6, "max": 9, "classificacao": "Risco muito alto"},
            {"min": 10, "max": 12, "classificacao": "Risco alto"},
            {"min": 13, "max": 14, "classificacao": "Risco moderado"},
            {"min": 15, "max": 18, "classificacao": "Risco baixo"},
            {"min": 19, "max": 23, "classificacao": "Sem risco"},
        ],
    },
    "morse": {
        "codigo": "morse",
        "versao": "1",
        "tipo": "Risco de queda",
        "instrumento": "Morse",
        "nome": "Escala de Quedas de Morse",
        "descricao": "Risco de queda. Quanto maior a pontuação, maior o risco.",
        "itens": [
            {"codigo": "historico_quedas", "texto": "Histórico de quedas", "opcoes": _opcoes(
                ("nao", "Não", 0), ("sim", "Sim", 25))},
            {"codigo": "diagnostico_secundario", "texto": "Diagnóstico secundário", "opcoes": _opcoes(
                ("nao", "Não", 0), ("sim", "Sim", 15))},
            {"codigo": "auxilio_deambulacao", "texto": "Auxílio na deambulação", "opcoes": _opcoes(
                ("nenhum", "Nenhum, acamado ou auxiliado por profissional", 0),
                ("muleta_bengala_andador", "Muletas, bengala ou andador", 15),
                ("mobiliario", "Apoia-se no mobiliário para andar", 30))},
            {"codigo": "terapia_endovenosa", "texto": "Terapia endovenosa ou cateter venoso", "opcoes": _opcoes(
                ("nao", "Não", 0), ("sim", "Sim", 20))},
            {"codigo": "marcha", "texto": "Marcha", "opcoes": _opcoes(
                ("normal", "Normal, sem deambulação, acamado ou cadeira de rodas", 0),
                ("fraca", "Fraca", 10), ("comprometida", "Comprometida ou cambaleante", 20))},
            {"codigo": "estado_mental", "texto": "Estado mental", "opcoes": _opcoes(
                ("orientado", "Orientado e capaz quanto à própria capacidade", 0),
                ("superestima", "Superestima a capacidade ou esquece limitações", 15))},
        ],
        "faixas": [
            {"min": 0, "max": 24, "classificacao": "Risco baixo"},
            {"min": 25, "max": 44, "classificacao": "Risco médio"},
            {"min": 45, "max": 125, "classificacao": "Risco alto"},
        ],
    },
}


class RespostasInvalidas(ValueError):
    """Respostas que nao fecham com o instrumento: o chamador responde 422."""

    def __init__(self, mensagem: str, **detalhes: Any):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.detalhes = detalhes


def obter(codigo: str | None) -> dict[str, Any] | None:
    return CATALOGO.get(codigo) if codigo else None


def listar() -> list[dict[str, Any]]:
    saida = []
    for inst in CATALOGO.values():
        minimo = sum(min(o["pontos"] for o in item["opcoes"]) for item in inst["itens"])
        maximo = sum(max(o["pontos"] for o in item["opcoes"]) for item in inst["itens"])
        saida.append({**inst, "pontuacao_minima": minimo, "pontuacao_maxima": maximo})
    return saida


def calcular(inst: dict[str, Any], respostas: dict[str, Any]) -> tuple[float, str]:
    """Pontuacao e classificacao a partir das respostas (todos os itens, opcao valida)."""
    itens = {item["codigo"]: item for item in inst["itens"]}
    faltando = [c for c in itens if c not in respostas]
    desconhecidos = sorted(c for c in respostas if c not in itens)
    if faltando or desconhecidos:
        raise RespostasInvalidas("Responda todos os itens da escala, e só eles.",
                                 itens_faltando=faltando, itens_desconhecidos=desconhecidos)
    total = 0
    for codigo, item in itens.items():
        escolha = respostas[codigo]
        opcao = next((o for o in item["opcoes"] if isinstance(escolha, str) and o["codigo"] == escolha), None)
        if opcao is None:
            raise RespostasInvalidas(f"Opção inválida no item {item['texto']}.", item=codigo,
                                     opcoes=[o["codigo"] for o in item["opcoes"]])
        total += opcao["pontos"]
    faixa = next((f for f in inst["faixas"] if f["min"] <= total <= f["max"]), None)
    if faixa is None:  # catalogo incoerente: nunca deve acontecer (testado).
        raise RuntimeError(f"pontuacao {total} sem faixa em {inst['codigo']} v{inst['versao']}")
    return float(total), faixa["classificacao"]


# E1.8 (#374, P8): grau de dependencia SUGERIDO pela Katz calculada (versao 1:
# 6 AVDs, um ponto por atividade sem ajuda). Faixas da RDC 502/2021 lidas pelo
# QA: Grau I sem dependencia; Grau II ate 3 AVDs dependentes; Grau III a partir
# de 4. E so sugestao (aviso na confirmacao); o grau continua confirmado por
# uma pessoa (D6). Conferencia do Responsavel Tecnico pendente, como as faixas.
KATZ_AVDS = 6
KATZ_GRAU_II_ATE = 3


def grau_sugerido_katz(pontuacao: float | None) -> tuple[str | None, int | None]:
    """(grau, AVDs com dependencia) a partir da pontuacao da Katz v1; (None, None) se nao der para calcular."""
    if pontuacao is None or pontuacao != int(pontuacao) or not 0 <= pontuacao <= KATZ_AVDS:
        return None, None
    dependentes = KATZ_AVDS - int(pontuacao)
    if dependentes == 0:
        return "Grau I", 0
    return ("Grau II" if dependentes <= KATZ_GRAU_II_ATE else "Grau III"), dependentes


def grau_da_avaliacao(avaliacao) -> tuple[bool, str | None, int | None]:
    """(origina_grau, grau_sugerido, dependentes). So a Katz origina grau (P8); so a calculada sugere."""
    if codigo_da_avaliacao(avaliacao) != "katz":
        return False, None, None
    calculada = (getattr(avaliacao, "escore_origem", None) == "calculado"
                 and getattr(avaliacao, "instrumento_codigo", None) == "katz"
                 and getattr(avaliacao, "instrumento_versao", None) == "1")
    grau, dependentes = grau_sugerido_katz(avaliacao.pontuacao) if calculada else (None, None)
    return True, grau, dependentes


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).strip()


# D5: o epônimo identifica a escala em qualquer grafia antiga ("katz",
# "Índice de Katz", "Escala de Braden"...). Texto com dois epônimos e ambiguo.
_EPONIMOS = {"katz": "katz", "lawton": "lawton", "braden": "braden", "morse": "morse"}


def codigo_canonico(*textos: str | None) -> str | None:
    """Codigo do catalogo que os textos (tipo, instrumento) nomeiam; None se nenhum ou ambiguo."""
    achados = set()
    for texto in textos:
        if texto:
            for palavra in normalizar(texto).split():
                if palavra in _EPONIMOS:
                    achados.add(_EPONIMOS[palavra])
    return achados.pop() if len(achados) == 1 else None


def codigo_da_avaliacao(avaliacao) -> str | None:
    """Instrumento do catalogo de uma avaliacao gravada, calculada ou antiga."""
    return avaliacao.instrumento_codigo or codigo_canonico(avaliacao.tipo, avaliacao.instrumento)
