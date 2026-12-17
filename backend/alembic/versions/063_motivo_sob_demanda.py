"""#435 (Fase B, M2): motivo da dose sob demanda do SOS.

A dose do SOS nasce junto da administração (``doses_previstas.origem =
'sob_demanda'``, 062). O motivo de ter sido necessária naquela hora pertence a
essa dose, não ao registro: ``administracoes.justificativa`` continua sendo o
motivo de recusa, e um estorno com substituto troca o registro mas mantém a dose
e o motivo.

``doses_previstas.motivo_sob_demanda``: obrigatório na dose sob demanda e vazio
na programada. Sem recriar tabela (padrão 032/040/062): CHECK de coluna no
SQLite e CHECK nomeado no PostgreSQL. Downgrade recusa se houver motivo
gravado.

Revision ID: 063_motivo_sob_demanda
Revises: 062_posologia_sos
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "063_motivo_sob_demanda"
down_revision: Union[str, None] = "062_posologia_sos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Cópia literal do CHECK de models.py: migration não importa a aplicação.
CK_MOTIVO = (
    "(origem = 'sob_demanda' AND motivo_sob_demanda IS NOT NULL AND length(trim(motivo_sob_demanda)) > 0) OR "
    "(origem <> 'sob_demanda' AND motivo_sob_demanda IS NULL)"
)


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("063 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    bind = op.get_bind()
    if _dialeto(bind) == "sqlite":
        op.execute("ALTER TABLE doses_previstas ADD COLUMN motivo_sob_demanda TEXT "
                   f"CONSTRAINT ck_doses_motivo_sob_demanda CHECK ({CK_MOTIVO})")
        return
    op.add_column("doses_previstas", sa.Column("motivo_sob_demanda", sa.Text(), nullable=True))
    op.create_check_constraint("ck_doses_motivo_sob_demanda", "doses_previstas", CK_MOTIVO)


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    gravados = bind.execute(sa.text(
        "SELECT count(*) FROM doses_previstas WHERE motivo_sob_demanda IS NOT NULL")).scalar()
    if gravados:
        raise RuntimeError(f"063 recusa downgrade: {gravados} doses sob demanda com motivo")
    if dialeto == "postgresql":
        op.drop_constraint("ck_doses_motivo_sob_demanda", "doses_previstas", type_="check")
    op.execute("ALTER TABLE doses_previstas DROP COLUMN motivo_sob_demanda")
