"""Pós-QA E3 (#417): refeição da intervenção do PAIS, para o "Quanto comeu".

Até aqui o "Quanto comeu" aparecia quando o nome da intervenção parecia
refeição. Agora a intervenção diz qual refeição é, num campo fixo
(DESJEJUM, COLACAO, ALMOCO, LANCHE_TARDE, JANTAR, CEIA), validado na API
como os demais campos de lista do PAIS (E3.6). Coluna opcional: o que já
existe fica sem refeição até alguém marcar.

Downgrade recusa se houver intervenção com refeição marcada.

Revision ID: 059_intervencao_refeicao
Revises: 058_registro_violencia
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "059_intervencao_refeicao"
down_revision: Union[str, None] = "058_registro_violencia"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "pais_intervencoes"


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("059 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    _dialeto(op.get_bind())
    op.add_column(TABELA, sa.Column("refeicao", sa.String(20), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} WHERE refeicao IS NOT NULL LIMIT 1")).first() is not None:
        raise RuntimeError("059 recusa downgrade: há intervenção com refeição marcada (nada é descartado)")
    # DROP COLUMN direto (SQLite >= 3.35 e PostgreSQL), como na 054.
    op.execute(sa.text(f"ALTER TABLE {TABELA} DROP COLUMN refeicao"))
