"""Sprint 6 (S6.1, #464): tipo de cuidado na intervenção e detalhes da execução.

- ``pais_intervencoes.tipo_cuidado``: lista fixa da aplicação (banho, troca_fralda,
  mudanca_decubito, alimentacao, controle_hidrico, outro), validada na API como
  os demais campos de lista do PAIS (#417). Opcional: o que já existe fica sem
  tipo até alguém marcar; nada é inferido pelo nome (D4).
- ``execucoes_cuidado.detalhes``: JSON opcional com os campos rápidos do tipo
  (ex.: fralda com diurese e aspecto; decúbito com posição), validado pela API
  conforme o tipo da intervenção, que o servidor lê. A execução segue
  append-only: corrigir é estornar e registrar o substituto.

Sem permissão nova. Downgrade recusa se houver tipo ou detalhes gravados.

Revision ID: 064_tipo_cuidado_detalhes
Revises: 063_motivo_sob_demanda
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "064_tipo_cuidado_detalhes"
down_revision: Union[str, None] = "063_motivo_sob_demanda"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("064 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    _dialeto(op.get_bind())
    op.add_column("pais_intervencoes", sa.Column("tipo_cuidado", sa.String(30), nullable=True))
    op.add_column("execucoes_cuidado", sa.Column("detalhes", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text("SELECT 1 FROM pais_intervencoes WHERE tipo_cuidado IS NOT NULL LIMIT 1")).first() is not None:
        raise RuntimeError("064 recusa downgrade: há intervenção com tipo de cuidado marcado (nada é descartado)")
    if bind.execute(sa.text("SELECT 1 FROM execucoes_cuidado WHERE detalhes IS NOT NULL LIMIT 1")).first() is not None:
        raise RuntimeError("064 recusa downgrade: há execução com detalhes registrados (nada é descartado)")
    # DROP COLUMN direto (SQLite >= 3.35 e PostgreSQL), como na 054 e na 059.
    op.execute(sa.text("ALTER TABLE execucoes_cuidado DROP COLUMN detalhes"))
    op.execute(sa.text("ALTER TABLE pais_intervencoes DROP COLUMN tipo_cuidado"))
