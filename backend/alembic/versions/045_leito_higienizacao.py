"""#361 (Sprint 3, Issue A): leito em higienizacao.

Amplia a CHECK de ``quartos_leitos.situacao`` (008) com ``higienizacao``: leito
sem ocupante e indisponivel, que ``alocar``/``transferencia`` ja recusam (exigem
``livre``). Nenhum dado e reescrito.

No SQLite a CHECK so muda recriando a tabela (batch). Os dois indices unicos
parciais sao removidos antes e recriados depois com o mesmo WHERE (a reflexao
perde o WHERE; mesmo cuidado da 028/038). Sem gatilhos nesta tabela.
Downgrade recusa se houver leito em ``higienizacao``.

Revision ID: 045_leito_higienizacao
Revises: 044_escore_avaliacao
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "045_leito_higienizacao"
down_revision: Union[str, None] = "044_escore_avaliacao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "quartos_leitos"
CK_NOME = "ck_quartos_leitos_situacao"
SITUACAO_008 = "situacao IN ('livre','reservado','bloqueado','manutencao','inativo')"
SITUACAO_045 = "situacao IN ('livre','reservado','bloqueado','manutencao','higienizacao','inativo')"

# Indices parciais da tabela (models.QuartoLeito), recriados com o WHERE original.
SEM_UNIDADE = "unidade IS NULL"
COM_OCUPANTE = "residente_atual_id IS NOT NULL"


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("045 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _trocar_check(situacao: str) -> None:
    if _dialeto(op.get_bind()) == "postgresql":
        op.drop_constraint(CK_NOME, TABELA, type_="check")
        op.create_check_constraint(CK_NOME, TABELA, situacao)
        return
    op.drop_index("uq_quartos_leitos_inst_quarto_leito", table_name=TABELA)
    op.drop_index("uq_quartos_leitos_residente_ativo", table_name=TABELA)
    with op.batch_alter_table(TABELA) as batch:
        batch.drop_constraint(CK_NOME, type_="check")
        batch.create_check_constraint(CK_NOME, situacao)
    op.create_index("uq_quartos_leitos_inst_quarto_leito", TABELA, ["instituicao_id", "quarto", "leito"],
                    unique=True, sqlite_where=sa.text(SEM_UNIDADE))
    op.create_index("uq_quartos_leitos_residente_ativo", TABELA, ["instituicao_id", "residente_atual_id"],
                    unique=True, sqlite_where=sa.text(COM_OCUPANTE))


def upgrade() -> None:
    _trocar_check(SITUACAO_045)


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} WHERE situacao = 'higienizacao' LIMIT 1")).first() is not None:
        raise RuntimeError("045 recusa downgrade: ha leito em 'higienizacao' (nada e reescrito)")
    _trocar_check(SITUACAO_008)
