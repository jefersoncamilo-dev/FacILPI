"""#337: tabela ``auditoria`` append-only no banco.

Ate aqui a trilha so era protegida pela aplicacao (a API de auditoria e somente
leitura). Esta migration impede UPDATE, DELETE e TRUNCATE direto no banco, no
mesmo padrao de ``admissao_historico`` (016). No SQLite tambem bloqueia INSERT
que reaproveite um id existente, porque ``INSERT OR REPLACE`` apaga a linha
antiga sem disparar o gatilho de DELETE.

Nenhum dado e lido, apagado ou reescrito. Downgrade remove so os gatilhos.

Revision ID: 039_auditoria_append_only
Revises: 038_alerta_encerramento_saida
"""

from typing import Sequence, Union

from alembic import op

revision: str = "039_auditoria_append_only"
down_revision: Union[str, None] = "038_alerta_encerramento_saida"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MENSAGEM = "auditoria append-only"
SQLITE_TRIGGERS = ("auditoria_no_replace", "auditoria_no_update", "auditoria_no_delete")


def _dialeto() -> str:
    nome = op.get_bind().dialect.name
    if nome not in ("sqlite", "postgresql"):
        raise RuntimeError("039 suporta somente SQLite e PostgreSQL")
    return nome


def upgrade() -> None:
    if _dialeto() == "sqlite":
        op.execute(
            "CREATE TRIGGER auditoria_no_replace BEFORE INSERT ON auditoria "
            "WHEN EXISTS (SELECT 1 FROM auditoria WHERE id = NEW.id) "
            f"BEGIN SELECT RAISE(ABORT, '{MENSAGEM}'); END"
        )
        for acao in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER auditoria_no_{acao.lower()} BEFORE {acao} ON auditoria "
                f"BEGIN SELECT RAISE(ABORT, '{MENSAGEM}'); END"
            )
    else:
        op.execute(
            "CREATE FUNCTION auditoria_append_only() RETURNS trigger LANGUAGE plpgsql AS "
            f"$$ BEGIN RAISE EXCEPTION '{MENSAGEM}'; END; $$"
        )
        op.execute(
            "CREATE TRIGGER auditoria_append_only BEFORE UPDATE OR DELETE ON auditoria "
            "FOR EACH ROW EXECUTE FUNCTION auditoria_append_only()"
        )
        op.execute(
            "CREATE TRIGGER auditoria_no_truncate BEFORE TRUNCATE ON auditoria "
            "FOR EACH STATEMENT EXECUTE FUNCTION auditoria_append_only()"
        )


def downgrade() -> None:
    if _dialeto() == "sqlite":
        for nome in SQLITE_TRIGGERS:
            op.execute(f"DROP TRIGGER IF EXISTS {nome}")
    else:
        op.execute("DROP TRIGGER IF EXISTS auditoria_no_truncate ON auditoria")
        op.execute("DROP TRIGGER IF EXISTS auditoria_append_only ON auditoria")
        op.execute("DROP FUNCTION IF EXISTS auditoria_append_only()")
