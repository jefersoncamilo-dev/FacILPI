"""#438 (Fase B, Sprint 4, S4.1): categoria enumerada da intercorrência.

``intercorrencias.tipo`` continua o texto livre ("descrição curta", D2). A nova
``categoria`` é a classificação do evento adverso, para contar sem regex no
texto (anamnese) e, depois, para os indicadores (S4.3):
``queda | lesao_pressao | infeccao | broncoaspiracao | evasao | outra`` (D1).

NOT NULL com default ``'outra'``: todo o legado fica ``outra``, sem heurística
de texto (os dados da homologação são sintéticos). Sem recriar a tabela (padrão
063): CHECK de coluna no SQLite e CHECK nomeado no PostgreSQL. O downgrade
recusa se houver categoria diferente de ``outra`` (perderia a classificação).

Revision ID: 067_categoria_intercorrencia
Revises: 066_tipo_cuidado_detalhes
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "067_categoria_intercorrencia"
down_revision: Union[str, None] = "066_tipo_cuidado_detalhes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Cópia literal do CHECK de models.py: migration não importa a aplicação.
CK_CATEGORIA = "categoria IN ('queda','lesao_pressao','infeccao','broncoaspiracao','evasao','outra')"


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("067 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    bind = op.get_bind()
    if _dialeto(bind) == "sqlite":
        op.execute("ALTER TABLE intercorrencias ADD COLUMN categoria VARCHAR(30) NOT NULL DEFAULT 'outra' "
                   f"CONSTRAINT ck_intercorrencias_categoria CHECK ({CK_CATEGORIA})")
        return
    op.add_column("intercorrencias", sa.Column("categoria", sa.String(30), nullable=False, server_default="outra"))
    op.create_check_constraint("ck_intercorrencias_categoria", "intercorrencias", CK_CATEGORIA)


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    classificadas = bind.execute(sa.text(
        "SELECT count(*) FROM intercorrencias WHERE categoria <> 'outra'")).scalar()
    if classificadas:
        raise RuntimeError(f"067 recusa downgrade: {classificadas} intercorrencias com categoria")
    if dialeto == "postgresql":
        op.drop_constraint("ck_intercorrencias_categoria", "intercorrencias", type_="check")
    op.execute("ALTER TABLE intercorrencias DROP COLUMN categoria")
