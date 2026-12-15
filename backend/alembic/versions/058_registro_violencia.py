"""Pós-QA E4.5 (P23): registro restrito de violência ou negligência.

Tabela ``registros_violencia``, separada da anamnese: tipo (física,
psicológica, financeira, institucional, outra), se houve denúncia ou registro,
observação. Não se edita nem se apaga: correção é estorno com motivo.

Permissões ``registro_violencia:ler`` e ``registro_violencia:registrar`` para
Serviço Social, Psicologia e RT (templates e clones). O Gestor também as
recebe no banco, como toda chave concedível (guarda R2 da 047), mas NÃO as
exerce (P23, padrão "não vê"): a matriz (``security.PERFIS_DO_REGISTRO_RESTRITO``)
veta as chaves a todo perfil fora dos três, inclusive Gestor e perfis criados
pela ILPI, na API, em ``/auth/permissoes`` e no editor de perfis. É o mesmo
desenho do ato clínico vetado ao Gestor (E2.4).

Downgrade recusa se houver registro gravado.

Revision ID: 058_registro_violencia
Revises: 057_anamnese_social
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "058_registro_violencia"
down_revision: Union[str, None] = "057_anamnese_social"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "registros_violencia"
PERFIS = ("assistente_social", "psicologo", "responsavel_tecnico", "ilpi_admin")
PERMISSOES = (
    {"id": "fac58000-0000-4000-8000-000000000001", "modulo": "registro_violencia", "acao": "ler",
     "chave": "registro_violencia:ler",
     "descricao": "Ver o registro restrito de violência ou negligência (cada leitura é auditada)."},
    {"id": "fac58000-0000-4000-8000-000000000002", "modulo": "registro_violencia", "acao": "registrar",
     "chave": "registro_violencia:registrar",
     "descricao": "Registrar ou estornar registro restrito de violência ou negligência."},
)


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("058 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"058 exige o template {chave_perfil}; execute as migrations em ordem")
    return [r[0] for r in perfis]


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    op.create_table(
        TABELA,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("tipo_outro", sa.String(120), nullable=True),
        sa.Column("ocorrido_em", sa.Date(), nullable=True),
        sa.Column("houve_denuncia", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("denuncia_detalhe", sa.String(500), nullable=True),
        sa.Column("observacao", sa.Text(), nullable=False),
        sa.Column("autor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("autor_nome", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("estornado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estornado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("motivo_estorno", sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_violencia_residente", ondelete="RESTRICT"),
        sa.CheckConstraint("tipo IN ('fisica','psicologica','financeira','institucional','outra')",
                           name="ck_violencia_tipo"),
        sa.CheckConstraint("tipo != 'outra' OR tipo_outro IS NOT NULL", name="ck_violencia_outra"),
        sa.CheckConstraint("estornado_em IS NULL OR (estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL)",
                           name="ck_violencia_estorno"),
    )
    op.create_index("ix_violencia_residente", TABELA, ["ilpi_id", "residente_id"])

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
        for perfil_chave in PERFIS:
            for perfil in _perfis(bind, perfil_chave):
                bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                             {"p": perfil, "m": p["id"]})


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("058 recusa downgrade: há registro restrito gravado (histórico não é apagado)")
    for p in PERMISSOES:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": p["id"]})
        bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": p["id"]})
    op.drop_index("ix_violencia_residente", table_name=TABELA)
    op.drop_table(TABELA)
