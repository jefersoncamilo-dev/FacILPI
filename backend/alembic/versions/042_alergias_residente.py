"""#344 (Sprint 1, PR A): alergias estruturadas do residente.

Ate aqui a alergia era texto livre em ``residentes.alergias``, editavel por
quem tinha ``residentes:atualizar`` (inclusive o perfil Administrativo).

- Tabela ``alergias_residente``: uma linha por alergia (``substancia``, ``tipo``
  medicamento/alimento/outro, ``gravidade``, ``reacao``) ou pelo estado
  explicito ``nenhuma_conhecida`` ("nega alergias conhecidas", sem substancia).
  Residente e ILPI por FK composta. Nada e editado: corrigir = inativar com
  motivo (CHECK: inativacao vem completa ou nao vem) e registrar de novo. No
  maximo um ``nenhuma_conhecida`` ativo por residente (unico parcial).
- D7 (04/12/2026): ``alergias:ler`` para Cuidador, Enfermagem, Medico, RT e
  ilpi_admin (que manteve as leituras clinicas na 034); ``alergias:registrar`` e
  ``alergias:inativar`` so para Enfermagem, Medico e RT. Template e clones, por
  chave. Administrativo e Platform Superuser nao recebem.
- D6: o texto legado nao e migrado (seria inferencia clinica); a coluna fica,
  so leitura, fora do contrato de escrita do residente.

Downgrade recusa se houver qualquer alergia registrada (historico clinico nao
e apagado) ou vinculo externo das chaves novas.

Revision ID: 042_alergias_residente
Revises: 041_estorno_intercorrencia
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "042_alergias_residente"
down_revision: Union[str, None] = "041_estorno_intercorrencia"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "alergias_residente"
PERMISSOES = (
    {"id": "fac42000-0000-4000-8000-000000000001", "modulo": "alergias", "acao": "ler",
     "chave": "alergias:ler", "descricao": "Ver as alergias dos residentes da ILPI atual."},
    {"id": "fac42000-0000-4000-8000-000000000002", "modulo": "alergias", "acao": "registrar",
     "chave": "alergias:registrar", "descricao": "Registrar alergia de residente na ILPI atual."},
    {"id": "fac42000-0000-4000-8000-000000000003", "modulo": "alergias", "acao": "inativar",
     "chave": "alergias:inativar", "descricao": "Inativar alergia de residente, com motivo, na ILPI atual."},
)
GRANTS = {
    "alergias:ler": ("cuidador", "enfermagem", "medico", "responsavel_tecnico", "ilpi_admin"),
    "alergias:registrar": ("enfermagem", "medico", "responsavel_tecnico"),
    "alergias:inativar": ("enfermagem", "medico", "responsavel_tecnico"),
}

CK_CONTEUDO = (
    "(tipo = 'nenhuma_conhecida' AND substancia IS NULL AND gravidade IS NULL AND reacao IS NULL) OR "
    "(tipo IN ('medicamento','alimento','outro') AND substancia IS NOT NULL AND length(trim(substancia)) > 0 "
    "AND gravidade IN ('leve','moderada','grave','desconhecida'))"
)
CK_INATIVACAO = (
    "(inativada_em IS NULL AND inativada_por IS NULL AND motivo_inativacao IS NULL) OR "
    "(inativada_em IS NOT NULL AND inativada_por IS NOT NULL AND motivo_inativacao IS NOT NULL "
    "AND length(trim(motivo_inativacao)) > 0)"
)


def _dialeto(bind) -> None:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("042 suporta somente SQLite e PostgreSQL")


def _id(chave: str) -> str:
    return next(p["id"] for p in PERMISSOES if p["chave"] == chave)


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    op.create_table(
        TABELA,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), nullable=False),
        sa.Column("tipo", sa.String(30), nullable=False),
        sa.Column("substancia", sa.String(255), nullable=True),
        sa.Column("gravidade", sa.String(20), nullable=True),
        sa.Column("reacao", sa.Text(), nullable=True),
        sa.Column("autor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("inativada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inativada_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("motivo_inativacao", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_alergias_residente_ilpi", ondelete="RESTRICT"),
        sa.CheckConstraint(CK_CONTEUDO, name="ck_alergias_conteudo"),
        sa.CheckConstraint(CK_INATIVACAO, name="ck_alergias_inativacao"),
    )
    op.create_index("ix_alergias_ilpi_residente", TABELA, ["ilpi_id", "residente_id"])
    op.create_index("uq_alergias_nenhuma_ativa", TABELA, ["residente_id"], unique=True,
                    sqlite_where=sa.text("tipo = 'nenhuma_conhecida' AND inativada_em IS NULL"),
                    postgresql_where=sa.text("tipo = 'nenhuma_conhecida' AND inativada_em IS NULL"))

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
    for chave, perfis_chave in GRANTS.items():
        for perfil_chave in perfis_chave:
            perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": perfil_chave}).all()
            if not any(r[1] is None for r in perfis):
                raise RuntimeError(f"042 exige o template {perfil_chave}; execute as migrations em ordem")
            for (perfil, _) in perfis:
                bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                             {"p": perfil, "m": _id(chave)})


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("042 recusa downgrade: ha alergias registradas (historico clinico nao e apagado)")
    for chave, perfis_chave in GRANTS.items():
        vinculos = bind.execute(sa.text(
            "SELECT pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "WHERE pp.permissao_id = :m"), {"m": _id(chave)}).scalars().all()
        fora = sorted(set(vinculos) - set(perfis_chave))
        if fora:
            raise RuntimeError(f"042 recusa downgrade: vinculos externos a {chave}: {fora}")
    for p in PERMISSOES:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": p["id"]})
        bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": p["id"]})
    op.drop_index("uq_alergias_nenhuma_ativa", table_name=TABELA)
    op.drop_index("ix_alergias_ilpi_residente", table_name=TABELA)
    op.drop_table(TABELA)
