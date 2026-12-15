"""#373 (pós-QA E1.6): faixas de sinais vitais por ILPI.

``parametros_ilpi.limites_sinais_vitais`` (JSON): por sinal, faixa possível
(fora dela o valor é recusado) e faixa de alerta (aceito, destacado, vira
alerta e entra na Passagem). Sem valor padrão (decisão P6): NULL = nada
bloqueado nem alertado além do que já existia. Validação do conteúdo na API.

Revision ID: 049_limites_sinais_vitais
Revises: 048_janela_tolerancia
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "049_limites_sinais_vitais"
down_revision: Union[str, None] = "048_janela_tolerancia"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("049 suporta somente SQLite e PostgreSQL")
    bind.execute(sa.text("ALTER TABLE parametros_ilpi ADD COLUMN limites_sinais_vitais JSON"))


def downgrade() -> None:
    bind = op.get_bind()
    n = bind.execute(sa.text("SELECT count(*) FROM parametros_ilpi WHERE limites_sinais_vitais IS NOT NULL")).scalar()
    if n:
        raise RuntimeError(f"049 recusa downgrade: {n} ILPIs com faixas de sinais vitais configuradas")
    bind.execute(sa.text("ALTER TABLE parametros_ilpi DROP COLUMN limites_sinais_vitais"))
