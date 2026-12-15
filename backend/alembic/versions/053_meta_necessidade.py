"""#E3.6 (pós-QA, D42): meta do PAIS ligada a uma necessidade.

Coluna nova e anulável ``pais_metas.necessidade_id`` (FK para
``pais_necessidades``), no mesmo desenho de ``pais_intervencoes.necessidade_id``
(013): o mesmo plano é conferido na aplicação. Metas já gravadas ficam sem
necessidade (nada é reescrito nem descartado).

Downgrade recusa se alguma meta já estiver ligada a uma necessidade.

Revision ID: 053_meta_necessidade
Revises: 052_residente_medicos
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "053_meta_necessidade"
down_revision: Union[str, None] = "052_residente_medicos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "pais_metas"
INDICE = "ix_pais_metas_necessidade"


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("053 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    if _dialeto(op.get_bind()) == "postgresql":
        op.add_column(TABELA, sa.Column(
            "necessidade_id", sa.String(36),
            sa.ForeignKey("pais_necessidades.id", name="fk_pais_metas_necessidade"), nullable=True))
    else:
        # SQLite: FK nomeada só recriando a tabela (batch). pais_metas não tem
        # gatilho nem índice parcial (013), então a cópia preserva tudo.
        with op.batch_alter_table(TABELA) as batch:
            batch.add_column(sa.Column("necessidade_id", sa.String(36), nullable=True))
            batch.create_foreign_key("fk_pais_metas_necessidade", "pais_necessidades", ["necessidade_id"], ["id"])
    op.create_index(INDICE, TABELA, ["necessidade_id"])


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} WHERE necessidade_id IS NOT NULL LIMIT 1")).first() is not None:
        raise RuntimeError("053 recusa downgrade: há meta ligada a necessidade (nada é descartado)")
    op.drop_index(INDICE, table_name=TABELA)
    if dialeto == "postgresql":
        op.drop_constraint("fk_pais_metas_necessidade", TABELA, type_="foreignkey")
        op.drop_column(TABELA, "necessidade_id")
    else:
        with op.batch_alter_table(TABELA) as batch:
            batch.drop_column("necessidade_id")
