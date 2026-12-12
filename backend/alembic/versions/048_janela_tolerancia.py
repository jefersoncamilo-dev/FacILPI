"""#372 (pós-QA E1.3/E1.4): janela de tolerância e justificativa de divergência.

- ``parametros_ilpi`` (nova, 1:1 com ``instituicoes``): parâmetros operacionais
  da ILPI. Começa com a janela de tolerância (minutos antes e depois do horário
  previsto), separada para dose e cuidado. Sem valor padrão (decisão P5
  pendente): sem linha ou NULL = janela não configurada, nenhuma checagem de
  horário. Tabela própria em vez de colunas em ``instituicoes`` para não
  acoplar o modelo ORM de ``Instituicao`` a esta revisão.
- ``administracoes`` e ``execucoes_cuidado``: ``divergencias`` (lista JSON das
  divergências que o registro confirmou, ex.: quantidade, antecipada) e
  ``justificativa_divergencia``. Gravadas só na inserção (append-only).

Colunas novas sem CHECK: ADD/DROP COLUMN simples nos dois bancos, sem recriar
tabelas (o batch do SQLite reescreveria os índices parciais). Os limites (0 a
1440) são validados na API. Downgrade recusa se houver registro com divergência
justificada ou janela configurada.

Revision ID: 048_janela_tolerancia
Revises: 047_perfis_padrao
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "048_janela_tolerancia"
down_revision: Union[str, None] = "047_perfis_padrao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JANELAS = ("janela_dose_antes_min", "janela_dose_depois_min", "janela_cuidado_antes_min", "janela_cuidado_depois_min")
REGISTROS = ("administracoes", "execucoes_cuidado")


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("048 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    op.create_table(
        "parametros_ilpi",
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), primary_key=True),
        *[sa.Column(c, sa.Integer(), nullable=True) for c in JANELAS],
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
    )
    for tabela in REGISTROS:
        bind.execute(sa.text(f"ALTER TABLE {tabela} ADD COLUMN divergencias JSON"))
        bind.execute(sa.text(f"ALTER TABLE {tabela} ADD COLUMN justificativa_divergencia TEXT"))


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    for tabela in REGISTROS:
        n = bind.execute(sa.text(
            f"SELECT count(*) FROM {tabela} WHERE justificativa_divergencia IS NOT NULL")).scalar()
        if n:
            raise RuntimeError(f"048 recusa downgrade: {n} registros em {tabela} com divergencia justificada")
    configuradas = bind.execute(sa.text(
        "SELECT count(*) FROM parametros_ilpi WHERE " + " OR ".join(f"{c} IS NOT NULL" for c in JANELAS))).scalar()
    if configuradas:
        raise RuntimeError(f"048 recusa downgrade: {configuradas} ILPIs com janela de tolerancia configurada")
    for tabela in REGISTROS:
        bind.execute(sa.text(f"ALTER TABLE {tabela} DROP COLUMN justificativa_divergencia"))
        bind.execute(sa.text(f"ALTER TABLE {tabela} DROP COLUMN divergencias"))
    op.drop_table("parametros_ilpi")
