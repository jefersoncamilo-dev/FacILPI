"""Pós-QA E4.2 (D1, D2, D16; P19): requisitos da admissão configurados pela ILPI.

Três colunas anuláveis em ``parametros_ilpi`` (048), no mesmo padrão da janela
de tolerância e das faixas de sinais: NULL = a ILPI ainda não definiu, e a
admissão não inventa requisito (P19: "requisito configurável, sem fixar").

- ``documentos_obrigatorios_admissao``: lista de tipos de documento
  (ex.: ["RG", "CPF"]). Cada tipo sem documento validado vira pendência
  nomeada na etapa Documentação.
- ``escalas_obrigatorias_admissao``: códigos do catálogo de escalas
  (``escalas.CATALOGO``: katz, lawton, morse, braden). Cada uma vira requisito
  da etapa Avaliações, somado aos requisitos do próprio processo.
- ``grau_obrigatorio_admissao``: exige grau de dependência ativo para sair de
  Avaliações.

Nada é preenchido. Downgrade recusa se alguma ILPI já tiver configurado.

Revision ID: 055_requisitos_admissao
Revises: 054_residente_cadastro
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "055_requisitos_admissao"
down_revision: Union[str, None] = "054_residente_cadastro"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "parametros_ilpi"
COLUNAS = (
    ("documentos_obrigatorios_admissao", sa.JSON()),
    ("escalas_obrigatorias_admissao", sa.JSON()),
    ("grau_obrigatorio_admissao", sa.Boolean()),
)


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("055 suporta somente SQLite e PostgreSQL")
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
        raise RuntimeError("055 recusa downgrade: há ILPI com requisito de admissão configurado (nada é descartado)")
    for nome, _ in reversed(COLUNAS):
        op.execute(sa.text(f"ALTER TABLE {TABELA} DROP COLUMN {nome}"))
