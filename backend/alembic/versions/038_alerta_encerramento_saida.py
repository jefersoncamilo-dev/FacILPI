"""#173: estado de alerta encerrado pela saida do residente.

Com o N2 (#171) o residente que saiu deixa de gerar alertas, e um estado aberto
de alerta dele era encerrado como "resolvido pela fonte", o que nao e verdade.
Passa a encerrar como ``situacao='encerrado'`` / ``encerramento='saida'``. So
amplia as CHECKs de ``alerta_estados`` (026/028); nenhum dado e apagado ou
reescrito: estados ja encerrados como ``resolvido``/``fonte`` continuam assim.

No SQLite a CHECK so muda recriando a tabela (batch): o indice unico parcial e
removido antes e recriado depois, com o mesmo WHERE (como na 028). Downgrade
recusa se ja houver estado encerrado pela saida.

Revision ID: 038_alerta_encerramento_saida
Revises: 037_portal_familia_config
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "038_alerta_encerramento_saida"
down_revision: Union[str, None] = "037_portal_familia_config"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "alerta_estados"
ABERTO = "situacao IN ('assumido','em_atendimento')"

SITUACAO_028 = "situacao IN ('assumido','em_atendimento','resolvido','liberado','expirado')"
ENCERRAMENTO_028 = (
    "(situacao IN ('assumido','em_atendimento') AND encerrado_em IS NULL AND encerramento IS NULL) OR "
    "(situacao = 'resolvido' AND encerramento = 'fonte' AND encerrado_em IS NOT NULL) OR "
    "(situacao = 'liberado' AND encerramento = 'liberado' AND encerrado_em IS NOT NULL) OR "
    "(situacao = 'expirado' AND encerramento = 'janela' AND encerrado_em IS NOT NULL)"
)
SITUACAO_038 = "situacao IN ('assumido','em_atendimento','resolvido','liberado','expirado','encerrado')"
ENCERRAMENTO_038 = ENCERRAMENTO_028 + " OR (situacao = 'encerrado' AND encerramento = 'saida' AND encerrado_em IS NOT NULL)"


def _preflight(bind):
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("038 suporta somente SQLite e PostgreSQL")


def _trocar_checks(situacao: str, encerramento: str) -> None:
    op.drop_index("uq_alerta_estados_aberto", table_name=TABELA)
    with op.batch_alter_table(TABELA) as batch:
        batch.drop_constraint("ck_alerta_estados_situacao", type_="check")
        batch.drop_constraint("ck_alerta_estados_encerramento", type_="check")
        batch.create_check_constraint("ck_alerta_estados_situacao", situacao)
        batch.create_check_constraint("ck_alerta_estados_encerramento", encerramento)
    op.create_index("uq_alerta_estados_aberto", TABELA, ["ilpi_id", "alerta_id"], unique=True,
                    sqlite_where=sa.text(ABERTO), postgresql_where=sa.text(ABERTO))


def upgrade() -> None:
    _preflight(op.get_bind())
    _trocar_checks(SITUACAO_038, ENCERRAMENTO_038)


def downgrade() -> None:
    bind = op.get_bind()
    _preflight(bind)
    if bind.execute(sa.text("SELECT 1 FROM alerta_estados WHERE situacao = 'encerrado' LIMIT 1")).first() is not None:
        raise RuntimeError("038 recusa downgrade: ha estados 'encerrado' (historico nao e reescrito)")
    _trocar_checks(SITUACAO_028, ENCERRAMENTO_028)
