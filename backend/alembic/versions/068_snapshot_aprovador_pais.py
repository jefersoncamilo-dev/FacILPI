"""#473 (decisão do PO de 18/12, E5.2): foto do aprovador do PAIS no ato da aprovação.

A troca de RT nunca altera PAIS passados. Além de ``aprovador_funcionario_id``, o
servidor grava, no ato da aprovação, o nome e o registro profissional (conselho,
número e UF) do aprovador, lidos do cadastro de funcionário da identidade
autenticada (nunca do cliente). Plano aprovado antes desta migration fica sem
foto e continua lendo o cadastro como antes: nada é preenchido por suposição.

Sem permissão nova. Downgrade recusa se houver foto gravada.

Revision ID: 068_snapshot_aprovador_pais
Revises: 067_categoria_intercorrencia
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "068_snapshot_aprovador_pais"
down_revision: Union[str, None] = "067_categoria_intercorrencia"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUNAS = (
    ("aprovador_snapshot_nome", 255),
    ("aprovador_snapshot_conselho", 50),
    ("aprovador_snapshot_numero", 50),
    ("aprovador_snapshot_uf", 2),
)


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("068 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    _dialeto(op.get_bind())
    for nome, tamanho in COLUNAS:
        op.add_column("planos_cuidados", sa.Column(nome, sa.String(tamanho), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(
            "SELECT 1 FROM planos_cuidados WHERE aprovador_snapshot_nome IS NOT NULL LIMIT 1")).first() is not None:
        raise RuntimeError("068 recusa downgrade: há PAIS com a foto do aprovador gravada (nada é descartado)")
    # DROP COLUMN direto (SQLite >= 3.35 e PostgreSQL), como na 054, 059 e 064.
    for nome, _ in reversed(COLUNAS):
        op.execute(sa.text(f"ALTER TABLE planos_cuidados DROP COLUMN {nome}"))
