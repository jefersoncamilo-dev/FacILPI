"""#345 (Sprint 1, PR B): alerta de alergia e duplicidade na prescricao.

A ativacao (e a substituicao, que ativa a nova versao) confere o medicamento
contra as alergias ativas do residente e contra as outras prescricoes ativas ou
suspensas dele. Havendo alerta, a ativacao so segue com confirmacao explicita,
com justificativa, de quem tem ``prescricoes:confirmar_alerta``. O sistema
avisa; a pessoa decide; a decisao fica registrada aqui.

- Tabela ``prescricao_alertas``: uma linha por alerta confirmado (tipo, chave,
  referencia, retrato do texto mostrado, justificativa, quem e quando).
  Prescricao, residente e ILPI por FK composta. Append-only no banco (mesmo
  padrao da 039): sem UPDATE, DELETE, TRUNCATE nem ``INSERT OR REPLACE``.
- D4 (04/12/2026): ``prescricoes:confirmar_alerta`` para Enfermagem, Medico e
  RT, template e clones, por chave. Cuidador, Administrativo, ilpi_admin e
  Platform Superuser nao recebem.

Downgrade recusa se houver alerta confirmado (historico clinico nao e apagado)
ou vinculo externo da chave nova.

Revision ID: 043_alertas_prescricao
Revises: 042_alergias_residente
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "043_alertas_prescricao"
down_revision: Union[str, None] = "042_alergias_residente"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "prescricao_alertas"
MENSAGEM = "prescricao_alertas append-only"
SQLITE_TRIGGERS = ("prescricao_alertas_no_replace", "prescricao_alertas_no_update", "prescricao_alertas_no_delete")
PERMISSAO = {"id": "fac43000-0000-4000-8000-000000000001", "modulo": "prescricoes", "acao": "confirmar_alerta",
             "chave": "prescricoes:confirmar_alerta",
             "descricao": "Confirmar, com justificativa, alerta de alergia ou duplicidade ao ativar prescricao."}
PERFIS = ("enfermagem", "medico", "responsavel_tecnico")

CK_TIPO = "tipo IN ('alergia','duplicidade','alergia_texto_livre')"
CK_JUSTIFICATIVA = "length(trim(justificativa)) > 0"


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("043 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    op.create_table(
        TABELA,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), nullable=False),
        sa.Column("prescricao_id", sa.String(36), nullable=False),
        sa.Column("tipo", sa.String(30), nullable=False),
        sa.Column("chave", sa.String(120), nullable=False),
        sa.Column("referencia_id", sa.String(36), nullable=True),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("justificativa", sa.Text(), nullable=False),
        sa.Column("confirmado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("confirmado_em", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["prescricao_id", "ilpi_id", "residente_id"],
                                ["prescricoes.id", "prescricoes.ilpi_id", "prescricoes.residente_id"],
                                name="fk_prescricao_alertas_prescricao", ondelete="RESTRICT"),
        sa.CheckConstraint(CK_TIPO, name="ck_prescricao_alertas_tipo"),
        sa.CheckConstraint(CK_JUSTIFICATIVA, name="ck_prescricao_alertas_justificativa"),
        sa.UniqueConstraint("prescricao_id", "chave", name="uq_prescricao_alertas_chave"),
    )
    op.create_index("ix_prescricao_alertas_ilpi_prescricao", TABELA, ["ilpi_id", "prescricao_id"])

    if dialeto == "sqlite":
        op.execute(
            f"CREATE TRIGGER prescricao_alertas_no_replace BEFORE INSERT ON {TABELA} "
            f"WHEN EXISTS (SELECT 1 FROM {TABELA} WHERE id = NEW.id) "
            f"BEGIN SELECT RAISE(ABORT, '{MENSAGEM}'); END"
        )
        for acao in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER prescricao_alertas_no_{acao.lower()} BEFORE {acao} ON {TABELA} "
                f"BEGIN SELECT RAISE(ABORT, '{MENSAGEM}'); END"
            )
    else:
        op.execute(
            "CREATE FUNCTION prescricao_alertas_append_only() RETURNS trigger LANGUAGE plpgsql AS "
            f"$$ BEGIN RAISE EXCEPTION '{MENSAGEM}'; END; $$"
        )
        op.execute(
            f"CREATE TRIGGER prescricao_alertas_append_only BEFORE UPDATE OR DELETE ON {TABELA} "
            "FOR EACH ROW EXECUTE FUNCTION prescricao_alertas_append_only()"
        )
        op.execute(
            f"CREATE TRIGGER prescricao_alertas_no_truncate BEFORE TRUNCATE ON {TABELA} "
            "FOR EACH STATEMENT EXECUTE FUNCTION prescricao_alertas_append_only()"
        )

    bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                         "VALUES (:id, :modulo, :acao, :chave, :descricao)"), PERMISSAO)
    for perfil_chave in PERFIS:
        perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": perfil_chave}).all()
        if not any(r[1] is None for r in perfis):
            raise RuntimeError(f"043 exige o template {perfil_chave}; execute as migrations em ordem")
        for (perfil, _) in perfis:
            bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                         {"p": perfil, "m": PERMISSAO["id"]})


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("043 recusa downgrade: ha alertas confirmados (historico clinico nao e apagado)")
    vinculos = bind.execute(sa.text(
        "SELECT pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
        "WHERE pp.permissao_id = :m"), {"m": PERMISSAO["id"]}).scalars().all()
    fora = sorted(set(vinculos) - set(PERFIS))
    if fora:
        raise RuntimeError(f"043 recusa downgrade: vinculos externos a {PERMISSAO['chave']}: {fora}")
    bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": PERMISSAO["id"]})
    bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": PERMISSAO["id"]})
    if dialeto == "sqlite":
        for nome in SQLITE_TRIGGERS:
            op.execute(f"DROP TRIGGER IF EXISTS {nome}")
    else:
        op.execute(f"DROP TRIGGER IF EXISTS prescricao_alertas_no_truncate ON {TABELA}")
        op.execute(f"DROP TRIGGER IF EXISTS prescricao_alertas_append_only ON {TABELA}")
        op.execute("DROP FUNCTION IF EXISTS prescricao_alertas_append_only()")
    op.drop_index("ix_prescricao_alertas_ilpi_prescricao", table_name=TABELA)
    op.drop_table(TABELA)
