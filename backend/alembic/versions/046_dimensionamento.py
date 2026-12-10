"""#362 (Sprint 3, Issue B): dimensionamento por grau e turno.

- ``regras_dimensionamento`` (D2): regra por ILPI, versionada, sem edicao
  destrutiva. Uma versao ``ativa`` por ILPI; a nova substitui a anterior, que
  fica ``substituida`` com data. ``regra`` e JSON validado pela API (nenhum
  valor da RDC 502 no codigo: o RT grava e valida contra o texto vigente).
  ``referencia_normativa`` e ``justificativa`` obrigatorias; autor da sessao.
- ``funcionario_categorias`` (D5): categoria assistencial do funcionario em
  tabela propria (uma linha por funcionario, mesma ILPI por FK composta), lista
  fechada, sem preenchimento a partir de ``cargo``/``profissao``, com quem
  alterou e quando. Descreve; nao concede permissao. Tabela propria, e nao
  coluna em ``funcionarios``, para nao mudar o mapeamento de ``Funcionario``.
- D10: chaves ``dimensionamento:ler`` (enfermagem, RT, ilpi_admin) e
  ``dimensionamento:gerenciar`` (so RT), template e clones. Cuidador, medico e
  Platform Superuser nao recebem.

Downgrade recusa se houver regra gravada, categoria registrada ou vinculo
externo das chaves novas.

Revision ID: 046_dimensionamento
Revises: 045_leito_higienizacao
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "046_dimensionamento"
down_revision: Union[str, None] = "045_leito_higienizacao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "regras_dimensionamento"
CATEGORIAS = "funcionario_categorias"
# Copia literal de models.CATEGORIAS_ASSISTENCIAIS: migration nao importa o modelo.
CATEGORIA = "categoria IN ('cuidador','tecnico_enfermagem','enfermeiro','outra','nao_assistencial')"
CK_SITUACAO = "situacao IN ('ativa','substituida')"
CK_SUBSTITUICAO = "(situacao = 'ativa') = (substituida_em IS NULL)"
CK_TEXTOS = "length(trim(referencia_normativa)) > 0 AND length(trim(justificativa)) > 0"
ATIVA = "situacao = 'ativa'"

PERMISSOES = (
    {"id": "fac46000-0000-4000-8000-000000000001", "modulo": "dimensionamento", "acao": "ler",
     "chave": "dimensionamento:ler", "descricao": "Ver o dimensionamento da equipe por turno na ILPI atual."},
    {"id": "fac46000-0000-4000-8000-000000000002", "modulo": "dimensionamento", "acao": "gerenciar",
     "chave": "dimensionamento:gerenciar", "descricao": "Gravar nova versao da regra de dimensionamento da ILPI atual."},
)
GRANTS = {
    "dimensionamento:ler": ("enfermagem", "responsavel_tecnico", "ilpi_admin"),
    "dimensionamento:gerenciar": ("responsavel_tecnico",),
}


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("046 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _id(chave: str) -> str:
    return next(p["id"] for p in PERMISSOES if p["chave"] == chave)


def upgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    op.create_table(
        TABELA,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("versao", sa.Integer(), nullable=False),
        sa.Column("situacao", sa.String(20), nullable=False),
        sa.Column("regra", sa.JSON(), nullable=False),
        sa.Column("referencia_normativa", sa.Text(), nullable=False),
        sa.Column("justificativa", sa.Text(), nullable=False),
        sa.Column("criado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("substituida_em", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("ilpi_id", "versao", name="uq_regras_dimensionamento_versao"),
        sa.CheckConstraint(CK_SITUACAO, name="ck_regras_dimensionamento_situacao"),
        sa.CheckConstraint(CK_SUBSTITUICAO, name="ck_regras_dimensionamento_substituicao"),
        sa.CheckConstraint(CK_TEXTOS, name="ck_regras_dimensionamento_textos"),
    )
    op.create_index("uq_regras_dimensionamento_ativa", TABELA, ["ilpi_id"], unique=True,
                    sqlite_where=sa.text(ATIVA), postgresql_where=sa.text(ATIVA))

    op.create_table(
        CATEGORIAS,
        sa.Column("funcionario_id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("categoria", sa.String(30), nullable=False),
        sa.Column("atualizado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                                name="fk_funcionario_categorias_funcionario_ilpi", ondelete="RESTRICT"),
        sa.CheckConstraint(CATEGORIA, name="ck_funcionario_categorias_categoria"),
    )
    op.create_index("ix_funcionario_categorias_ilpi", CATEGORIAS, ["ilpi_id"])

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
    for chave, perfis_chave in GRANTS.items():
        for perfil_chave in perfis_chave:
            perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": perfil_chave}).all()
            if not any(r[1] is None for r in perfis):
                raise RuntimeError(f"046 exige o template {perfil_chave}; execute as migrations em ordem")
            for (perfil, _) in perfis:
                bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                             {"p": perfil, "m": _id(chave)})


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("046 recusa downgrade: ha regra de dimensionamento gravada (historico nao e apagado)")
    if bind.execute(sa.text(f"SELECT 1 FROM {CATEGORIAS} LIMIT 1")).first():
        raise RuntimeError("046 recusa downgrade: ha funcionario com categoria assistencial registrada")
    for chave, perfis_chave in GRANTS.items():
        vinculos = bind.execute(sa.text(
            "SELECT pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "WHERE pp.permissao_id = :m"), {"m": _id(chave)}).scalars().all()
        fora = sorted(set(vinculos) - set(perfis_chave))
        if fora:
            raise RuntimeError(f"046 recusa downgrade: vinculos externos a {chave}: {fora}")
    for p in PERMISSOES:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": p["id"]})
        bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": p["id"]})
    op.drop_index("ix_funcionario_categorias_ilpi", table_name=CATEGORIAS)
    op.drop_table(CATEGORIAS)
    op.drop_index("uq_regras_dimensionamento_ativa", table_name=TABELA)
    op.drop_table(TABELA)
