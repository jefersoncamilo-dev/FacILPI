"""Pós-QA E4.1 (D3) e identificação civil da E4.4: campos novos do cadastro.

Colunas anuláveis em ``residentes``:

- ``restricao_alimentar``: dieta à parte das alergias (as alergias seguem em
  ``alergias_residente``, 042). Lida por quem lê o cadastro (Nutrição,
  Enfermagem e Cuidador incluídos).
- identificação civil: ``apelido``, ``estado_civil``, ``naturalidade``,
  ``profissao`` e ``cidade_origem``.

Nada é preenchido nem copiado de outro campo (o texto geral ``restricoes``
continua como está). Downgrade recusa se alguma coluna nova tiver dado.

Revision ID: 054_residente_cadastro
Revises: 053_meta_necessidade
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "054_residente_cadastro"
down_revision: Union[str, None] = "053_meta_necessidade"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "residentes"
COLUNAS = (
    ("restricao_alimentar", sa.Text()),
    ("apelido", sa.String(100)),
    ("estado_civil", sa.String(30)),
    ("naturalidade", sa.String(120)),
    ("profissao", sa.String(120)),
    ("cidade_origem", sa.String(120)),
)


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("054 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    _dialeto(op.get_bind())
    for nome, tipo in COLUNAS:
        op.add_column(TABELA, sa.Column(nome, tipo, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    preenchida = " OR ".join(f"{nome} IS NOT NULL" for nome, _ in COLUNAS)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} WHERE {preenchida} LIMIT 1")).first() is not None:
        raise RuntimeError("054 recusa downgrade: há residente com campo novo preenchido (nada é descartado)")
    # DROP COLUMN direto (SQLite >= 3.35 e PostgreSQL): sem recriar a tabela,
    # que tem índices e FKs compostas de outras tabelas apontando para ela.
    for nome, _ in reversed(COLUNAS):
        op.execute(sa.text(f"ALTER TABLE {TABELA} DROP COLUMN {nome}"))
