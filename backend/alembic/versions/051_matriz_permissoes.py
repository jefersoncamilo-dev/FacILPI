"""#379 (pós-QA E2.0/E2.1/E2.4/E2.5): matriz perfil x ação nos perfis padrão.

A regra vive em ``security`` (``vedada_ao_perfil``) e vale na sessão mesmo que o
banco conceda a chave. Esta migration deixa o banco coerente com ela, para a tela
de perfis não mostrar como concedido o que não tem efeito:

- E2.4 (P11): o ``ilpi_admin`` e o ``administrativo`` perdem toda escrita dos
  módulos clínicos e de evolução (ato clínico e estorno clínico). Leituras ficam.
  Reverte em parte a R2 da 047 (#367): só os atos clínicos.
- E2.1 (P9, P10): ``prescricoes:criar``, ``prescricoes:atualizar`` e
  ``prescricoes:confirmar_alerta`` saem de Enfermagem e RT. Prescrever é do Médico.
- E2.5 (P12): a Katz não ganha chave no catálogo; ``security`` a deriva de
  ``avaliacoes:criar`` menos os perfis vedados (Fisioterapia, Nutrição, Gestor).

Templates e clones, por chave. Nenhuma permissão nova. Downgrade devolve as chaves
retiradas aos perfis dessas chaves (o estado da 050).

Revision ID: 051_matriz_permissoes
Revises: 050_faixa_seguranca_perfis
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "051_matriz_permissoes"
down_revision: Union[str, None] = "050_faixa_seguranca_perfis"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Cópia literal de security (migration não importa a aplicação).
MODULOS_DE_ATO_CLINICO = (
    "administracoes", "alergias", "avaliacoes", "execucoes", "grau_dependencia", "intercorrencias",
    "ocorrencias", "planos_cuidados", "prescricoes", "programacoes", "sinais_vitais",
)
PERFIS_SEM_ATO_CLINICO = ("ilpi_admin", "administrativo")
PRESCRICAO_ESCRITA = ("prescricoes:criar", "prescricoes:atualizar", "prescricoes:confirmar_alerta")
SEM_PRESCRICAO = ("enfermagem", "responsavel_tecnico")

# Estado da 050, para o downgrade: o que o ilpi_admin tinha de ato clínico.
ADMIN_NA_050 = (
    "administracoes:corrigir", "administracoes:criar", "alergias:inativar", "alergias:registrar",
    "avaliacoes:atualizar", "avaliacoes:corrigir", "avaliacoes:criar", "execucoes:corrigir", "execucoes:criar",
    "grau_dependencia:criar", "intercorrencias:atualizar", "intercorrencias:corrigir", "intercorrencias:criar",
    *(f"multidisciplinar.{a}:registrar" for a in ("enfermagem", "fisioterapia", "nutricao", "psicologia",
                                                  "servico_social")),
    "ocorrencias:cancelar", "planos_cuidados:aprovar", "planos_cuidados:atualizar", "planos_cuidados:criar",
    "planos_cuidados:encerrar", "planos_cuidados:revisar", *PRESCRICAO_ESCRITA,
    "programacoes:atualizar", "programacoes:criar", "programacoes:inativar",
    "sinais_vitais:corrigir", "sinais_vitais:criar",
)


def _ato_clinico(chave: str) -> bool:
    modulo, _, acao = chave.partition(":")
    return acao != "ler" and (modulo in MODULOS_DE_ATO_CLINICO or modulo.startswith("multidisciplinar."))


def _checar(bind) -> dict[str, str]:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("051 suporta somente SQLite e PostgreSQL")
    return dict(bind.execute(sa.text("SELECT chave, id FROM permissoes")).all())


def _perfis(bind, chaves) -> list[str]:
    return bind.execute(sa.text("SELECT id FROM perfis WHERE chave IN :c").bindparams(
        sa.bindparam("c", expanding=True)), {"c": list(chaves)}).scalars().all()


def _retirar(bind, perfil_chaves, permissao_ids) -> None:
    if not permissao_ids:
        return
    bind.execute(sa.text(
        "DELETE FROM perfil_permissoes WHERE permissao_id IN :m "
        "AND perfil_id IN (SELECT id FROM perfis WHERE chave IN :c)").bindparams(
            sa.bindparam("m", expanding=True), sa.bindparam("c", expanding=True)),
        {"m": list(permissao_ids), "c": list(perfil_chaves)})


def _conceder(bind, perfil_chaves, permissao_ids) -> None:
    for perfil in _perfis(bind, perfil_chaves):
        atuais = set(bind.execute(sa.text("SELECT permissao_id FROM perfil_permissoes WHERE perfil_id = :p"),
                                  {"p": perfil}).scalars().all())
        for permissao in permissao_ids:
            if permissao not in atuais:
                bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                             {"p": perfil, "m": permissao})


def upgrade() -> None:
    bind = op.get_bind()
    ids = _checar(bind)
    _retirar(bind, PERFIS_SEM_ATO_CLINICO, [i for c, i in ids.items() if _ato_clinico(c)])
    _retirar(bind, SEM_PRESCRICAO, [ids[c] for c in PRESCRICAO_ESCRITA if c in ids])


def downgrade() -> None:
    bind = op.get_bind()
    ids = _checar(bind)
    _conceder(bind, ("ilpi_admin",), [ids[c] for c in ADMIN_NA_050 if c in ids])
    _conceder(bind, SEM_PRESCRICAO, [ids[c] for c in PRESCRICAO_ESCRITA if c in ids])
