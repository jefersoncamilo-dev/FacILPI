"""#354 (Sprint 2, PR A): escore das escalas calculado no servidor.

Ate aqui a avaliacao gravava a pontuacao e a classificacao que a tela enviava.
Para as escalas do catalogo (``src/application/escalas.py``: Katz, Lawton,
Braden e Morse) o servidor passa a calcular as duas a partir das respostas.

- ``instrumento_codigo`` e ``instrumento_versao``: o instrumento do catalogo e a
  versao com que a avaliacao foi calculada (D2).
- ``escore_origem``: ``calculado`` (catalogo) ou ``informado`` (texto livre,
  como antes). CHECK: ``calculado`` exige codigo, versao, pontuacao e
  classificacao; ``informado`` nao aponta para o catalogo.

D4: toda avaliacao existente vira ``informado``. Nada e recalculado nem
reescrito. Downgrade recusa se ja houver avaliacao ``calculado`` (o historico
nao perde a origem do valor).

Revision ID: 044_escore_avaliacao
Revises: 043_alertas_prescricao
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "044_escore_avaliacao"
down_revision: Union[str, None] = "043_alertas_prescricao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "avaliacoes"
CK_NOME = "ck_avaliacoes_escore_origem"
# Copia literal de models.ESCORE_ORIGEM_CHECK: migration nao importa o modelo.
CK = (
    "(escore_origem = 'informado' AND instrumento_codigo IS NULL AND instrumento_versao IS NULL) OR "
    "(escore_origem = 'calculado' AND instrumento_codigo IS NOT NULL AND instrumento_versao IS NOT NULL "
    "AND pontuacao IS NOT NULL AND classificacao IS NOT NULL)"
)


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("044 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    bind = op.get_bind()
    if _dialeto(bind) == "sqlite":
        # Sem batch (mesma razao da 040): recriar a tabela quebraria FKs e
        # gatilhos anteriores. O CHECK entra na ultima coluna e cita as outras.
        op.execute(f"ALTER TABLE {TABELA} ADD COLUMN instrumento_codigo VARCHAR(30)")
        op.execute(f"ALTER TABLE {TABELA} ADD COLUMN instrumento_versao VARCHAR(20)")
        op.execute(f"ALTER TABLE {TABELA} ADD COLUMN escore_origem VARCHAR(20) NOT NULL DEFAULT 'informado' "
                   f"CONSTRAINT {CK_NOME} CHECK ({CK})")
    else:
        op.add_column(TABELA, sa.Column("instrumento_codigo", sa.String(30), nullable=True))
        op.add_column(TABELA, sa.Column("instrumento_versao", sa.String(20), nullable=True))
        # O server_default preenche as linhas existentes com 'informado' (D4).
        op.add_column(TABELA, sa.Column("escore_origem", sa.String(20), nullable=False, server_default="informado"))
        op.create_check_constraint(CK_NOME, TABELA, CK)


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} WHERE escore_origem = 'calculado' LIMIT 1")).first():
        raise RuntimeError("044 recusa downgrade: ha avaliacao com escore calculado (historico nao perde a origem)")
    if dialeto == "sqlite":
        # escore_origem primeiro: o CHECK dela cita as outras colunas.
        for coluna in ("escore_origem", "instrumento_versao", "instrumento_codigo"):
            op.execute(f"ALTER TABLE {TABELA} DROP COLUMN {coluna}")
    else:
        op.drop_constraint(CK_NOME, TABELA, type_="check")
        for coluna in ("escore_origem", "instrumento_versao", "instrumento_codigo"):
            op.drop_column(TABELA, coluna)
