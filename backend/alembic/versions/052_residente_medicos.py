"""#383 (pós-QA E2.2, P15): vínculo entre médico e residente.

Tabela nova ``residente_medicos``: o médico (funcionário) que acompanha a
residente. Vínculo simples (P15): sem regra de urgência ou plantonista; a
Emergência não é bloqueada. Um vínculo ativo por par residente x médico;
encerrar não apaga (histórico).

Downgrade recusa se houver vínculo registrado.

Revision ID: 052_residente_medicos
Revises: 051_matriz_permissoes
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "052_residente_medicos"
down_revision: Union[str, None] = "051_matriz_permissoes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("052 suporta somente SQLite e PostgreSQL")
    op.create_table(
        "residente_medicos",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), sa.ForeignKey("residentes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("funcionario_id", sa.String(36), sa.ForeignKey("funcionarios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("situacao", sa.String(20), nullable=False, server_default="ativo"),
        sa.Column("criado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("encerrado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("encerrado_em", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("situacao IN ('ativo','encerrado')", name="ck_residente_medicos_situacao"),
    )
    op.create_index("ix_residente_medicos_residente", "residente_medicos", ["ilpi_id", "residente_id"])
    op.create_index("uq_residente_medicos_ativo", "residente_medicos", ["residente_id", "funcionario_id"], unique=True,
                    sqlite_where=sa.text("situacao = 'ativo'"), postgresql_where=sa.text("situacao = 'ativo'"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM residente_medicos")).scalar_one():
        raise RuntimeError("052 recusa downgrade: há vínculos médico-residente registrados")
    op.drop_index("uq_residente_medicos_ativo", table_name="residente_medicos")
    op.drop_index("ix_residente_medicos_residente", table_name="residente_medicos")
    op.drop_table("residente_medicos")
