"""Pós-QA E5.2 (P24): a equipe multidisciplinar propõe meta e intervenção no PAIS.

Tabela ``pais_propostas``. A proposta não entra no plano sozinha: a RT a aceita
(vira meta ou intervenção do PAIS em elaboração do residente) ou a recusa com
motivo. Não se edita nem se apaga; a decisão fica registrada com autor e hora.

Permissão nova ``planos_cuidados:propor`` para Fisioterapia, Nutrição,
Psicologia e Serviço Social (templates e clones). O Gestor também a recebe no
banco, como toda chave concedível (guarda R2 da 047), mas não a exerce: é
escrita de módulo clínico, vetada a ele e ao Administrativo pela matriz E2.4
(``security.vedada_ao_perfil``). Aceitar e recusar usam ``planos_cuidados:aprovar``
(a RT). Nenhuma permissão do PIA muda (P25).

Downgrade recusa se houver proposta gravada.

Revision ID: 060_pais_propostas
Revises: 059_intervencao_refeicao
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "060_pais_propostas"
down_revision: Union[str, None] = "059_intervencao_refeicao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "pais_propostas"
PERFIS = ("fisioterapeuta", "nutricionista", "psicologo", "assistente_social", "ilpi_admin")
PERMISSAO = {"id": "fac60000-0000-4000-8000-000000000001", "modulo": "planos_cuidados", "acao": "propor",
             "chave": "planos_cuidados:propor",
             "descricao": "Propor meta ou intervenção no PAIS, para a RT aceitar ou recusar."}


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("060 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"060 exige o template {chave_perfil}; execute as migrations em ordem")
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
        sa.Column("descricao", sa.Text(), nullable=False),
        sa.Column("justificativa", sa.Text(), nullable=True),
        sa.Column("indicador", sa.String(255), nullable=True),
        sa.Column("valor_esperado", sa.String(255), nullable=True),
        sa.Column("prazo", sa.Date(), nullable=True),
        sa.Column("frequencia", sa.String(100), nullable=True),
        sa.Column("horario", sa.String(20), nullable=True),
        sa.Column("perfil_responsavel", sa.String(100), nullable=True),
        sa.Column("instrucoes", sa.Text(), nullable=True),
        sa.Column("autor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("autor_nome", sa.String(255), nullable=False),
        sa.Column("autor_perfil", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("situacao", sa.String(20), nullable=False, server_default="pendente"),
        sa.Column("decidido_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("decidido_por_nome", sa.String(255), nullable=True),
        sa.Column("decidido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("motivo_decisao", sa.String(500), nullable=True),
        sa.Column("plano_destino_id", sa.String(36), sa.ForeignKey("planos_cuidados.id", ondelete="RESTRICT"),
                  nullable=True),
        sa.Column("item_id", sa.String(36), nullable=True),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_pais_proposta_residente", ondelete="RESTRICT"),
        sa.CheckConstraint("tipo IN ('meta','intervencao')", name="ck_pais_proposta_tipo"),
        sa.CheckConstraint("situacao IN ('pendente','aceita','recusada')", name="ck_pais_proposta_situacao"),
        sa.CheckConstraint("situacao = 'pendente' OR (decidido_por IS NOT NULL AND decidido_em IS NOT NULL)",
                           name="ck_pais_proposta_decisao"),
        sa.CheckConstraint("situacao != 'recusada' OR motivo_decisao IS NOT NULL", name="ck_pais_proposta_recusa"),
        sa.CheckConstraint("situacao != 'aceita' OR (plano_destino_id IS NOT NULL AND item_id IS NOT NULL)",
                           name="ck_pais_proposta_aceite"),
    )
    op.create_index("ix_pais_proposta_residente", TABELA, ["ilpi_id", "residente_id", "situacao"])

    bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                         "VALUES (:id, :modulo, :acao, :chave, :descricao)"), PERMISSAO)
    for perfil_chave in PERFIS:
        for perfil in _perfis(bind, perfil_chave):
            bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                         {"p": perfil, "m": PERMISSAO["id"]})


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("060 recusa downgrade: há proposta de PAIS gravada (histórico não é apagado)")
    bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": PERMISSAO["id"]})
    bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": PERMISSAO["id"]})
    op.drop_index("ix_pais_proposta_residente", table_name=TABELA)
    op.drop_table(TABELA)
