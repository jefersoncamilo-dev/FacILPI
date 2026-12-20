"""Sprint 6 (S6.3, #465): balanço hídrico de 24 h.

- ``balanco_hidrico_registros``: entrada ou saída em mL, append-only (estorno com
  substituto opcional). Vias em lista fixa por tipo (D8). Volume de 1 a 5.000 mL
  como trava de digitação, não faixa clínica (D10). Saída "sem medida" sem volume
  (D9). Autor da sessão.
- ``balanco_hidrico_fechamentos``: foto dos totais de um período de 24 h, fechada
  pela Enfermagem ou pelo RT (D7, D11), append-only com estorno. No máximo um
  fechamento vigente por residente e início de período.
- ``parametros_ilpi.balanco_hidrico_hora_inicio``: hora local (0–23) em que o
  período começa; NULL = 07:00 (D5). Validada na API.
- Medidas rápidas (decisão do PO de 18/12): ``parametros_ilpi.balanco_hidrico_medidas``
  (JSON, lista de nome e volume em mL, validada na API) e
  ``balanco_hidrico_registros.medida`` (nome da medida usada, foto do ato).
- Chaves ``balanco_hidrico:ler|registrar|corrigir|fechar`` (D7), templates e
  clones por chave:
  - ler: Cuidador, Enfermagem, RT, Médico, Nutrição e Gestor;
  - registrar: Cuidador, Enfermagem e RT;
  - corrigir e fechar: Enfermagem e RT.
  O Gestor recebe no banco as quatro, como toda chave concedível (guarda R2 da
  047), mas não exerce as escritas: o módulo é de ato clínico
  (``security.MODULOS_DE_ATO_CLINICO``). ``fechar`` também é vetada pela matriz
  aos demais perfis padrão (``security.BALANCO_FECHAR``).

Sem alerta, faixa ou meta (D12). Downgrade recusa se houver registro ou fechamento.

Revision ID: 065_balanco_hidrico
Revises: 064_ficha_transferencia
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "065_balanco_hidrico"
down_revision: Union[str, None] = "064_ficha_transferencia"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

REGISTROS = "balanco_hidrico_registros"
FECHAMENTOS = "balanco_hidrico_fechamentos"
VIGENTE = "estornado_em IS NULL"

PERMISSOES = [
    {"id": "fac6b000-0000-4000-8000-000000000001", "modulo": "balanco_hidrico", "acao": "ler",
     "chave": "balanco_hidrico:ler", "descricao": "Ver o balanço hídrico do residente."},
    {"id": "fac6b000-0000-4000-8000-000000000002", "modulo": "balanco_hidrico", "acao": "registrar",
     "chave": "balanco_hidrico:registrar", "descricao": "Registrar entrada ou saída de líquidos no balanço hídrico."},
    {"id": "fac6b000-0000-4000-8000-000000000003", "modulo": "balanco_hidrico", "acao": "corrigir",
     "chave": "balanco_hidrico:corrigir", "descricao": "Estornar um registro do balanço hídrico."},
    {"id": "fac6b000-0000-4000-8000-000000000004", "modulo": "balanco_hidrico", "acao": "fechar",
     "chave": "balanco_hidrico:fechar", "descricao": "Fechar o balanço hídrico de 24 h ou estornar o fechamento."},
]
GRANTS = {
    "balanco_hidrico:ler": ("cuidador", "enfermagem", "responsavel_tecnico", "medico", "nutricionista", "ilpi_admin"),
    "balanco_hidrico:registrar": ("cuidador", "enfermagem", "responsavel_tecnico", "ilpi_admin"),
    "balanco_hidrico:corrigir": ("enfermagem", "responsavel_tecnico", "ilpi_admin"),
    "balanco_hidrico:fechar": ("enfermagem", "responsavel_tecnico", "ilpi_admin"),
}

_ESTORNO = ("(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) "
            "OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL "
            "AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)")


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("065 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"065 exige o template {chave_perfil}; execute as migrations em ordem")
    return [r[0] for r in perfis]


def _conceder(bind, permissao_id, perfis_chave):
    for chave in perfis_chave:
        for perfil in _perfis(bind, chave):
            ja = bind.execute(sa.text("SELECT 1 FROM perfil_permissoes WHERE perfil_id = :p AND permissao_id = :m"),
                              {"p": perfil, "m": permissao_id}).first()
            if not ja:
                bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                             {"p": perfil, "m": permissao_id})


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    op.create_table(
        REGISTROS,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("via", sa.String(20), nullable=False),
        sa.Column("volume_ml", sa.Integer(), nullable=True),
        sa.Column("medida", sa.String(40), nullable=True),
        sa.Column("sem_medida", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ocorrido_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("registrado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("autor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("observacao", sa.Text(), nullable=True),
        sa.Column("estornado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estornado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("motivo_estorno", sa.Text(), nullable=True),
        sa.Column("substitui_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_bh_registro_residente", ondelete="RESTRICT"),
        sa.UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_bh_registro_cadeia"),
        sa.ForeignKeyConstraint(["substitui_id", "ilpi_id", "residente_id"],
                                [f"{REGISTROS}.id", f"{REGISTROS}.ilpi_id", f"{REGISTROS}.residente_id"],
                                name="fk_bh_registro_substitui", ondelete="RESTRICT"),
        sa.CheckConstraint("tipo IN ('entrada','saida')", name="ck_bh_registro_tipo"),
        sa.CheckConstraint(
            "(tipo = 'entrada' AND via IN ('oral','enteral','parenteral','outra')) "
            "OR (tipo = 'saida' AND via IN ('diurese','evacuacao','vomito','drenagem','outra'))",
            name="ck_bh_registro_via"),
        sa.CheckConstraint(
            "(sem_medida = false AND volume_ml IS NOT NULL AND volume_ml BETWEEN 1 AND 5000) "
            "OR (sem_medida = true AND tipo = 'saida' AND volume_ml IS NULL)",
            name="ck_bh_registro_volume"),
        sa.CheckConstraint("medida IS NULL OR (sem_medida = false AND volume_ml IS NOT NULL)",
                           name="ck_bh_registro_medida"),
        sa.CheckConstraint(_ESTORNO, name="ck_bh_registro_estorno"),
    )
    op.create_index("ix_bh_registro_residente_ocorrido", REGISTROS, ["ilpi_id", "residente_id", "ocorrido_em"])
    op.create_index("uq_bh_registro_substitui", REGISTROS, ["substitui_id"], unique=True,
                    sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL"))

    op.create_table(
        FECHAMENTOS,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), nullable=False),
        sa.Column("periodo_inicio", sa.DateTime(timezone=True), nullable=False),
        sa.Column("periodo_fim", sa.DateTime(timezone=True), nullable=False),
        sa.Column("total_entrada_ml", sa.Integer(), nullable=False),
        sa.Column("total_saida_ml", sa.Integer(), nullable=False),
        sa.Column("saldo_ml", sa.Integer(), nullable=False),
        sa.Column("registros", sa.Integer(), nullable=False),
        sa.Column("saidas_sem_medida", sa.Integer(), nullable=False),
        sa.Column("observacao", sa.Text(), nullable=True),
        sa.Column("fechado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fechado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("estornado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estornado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("motivo_estorno", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_bh_fechamento_residente", ondelete="RESTRICT"),
        sa.CheckConstraint("periodo_fim > periodo_inicio", name="ck_bh_fechamento_periodo"),
        sa.CheckConstraint("total_entrada_ml >= 0 AND total_saida_ml >= 0 AND registros >= 0 AND saidas_sem_medida >= 0 "
                           "AND saidas_sem_medida <= registros AND saldo_ml = total_entrada_ml - total_saida_ml",
                           name="ck_bh_fechamento_totais"),
        sa.CheckConstraint(_ESTORNO, name="ck_bh_fechamento_estorno"),
    )
    op.create_index("ix_bh_fechamento_residente_periodo", FECHAMENTOS, ["ilpi_id", "residente_id", "periodo_inicio"])
    op.create_index("uq_bh_fechamento_vigente", FECHAMENTOS, ["residente_id", "periodo_inicio"], unique=True,
                    sqlite_where=sa.text(VIGENTE), postgresql_where=sa.text(VIGENTE))

    op.add_column("parametros_ilpi", sa.Column("balanco_hidrico_hora_inicio", sa.Integer(), nullable=True))
    op.add_column("parametros_ilpi", sa.Column("balanco_hidrico_medidas", sa.JSON(), nullable=True))

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
    ids = {p["chave"]: p["id"] for p in PERMISSOES}
    for chave, perfis_chave in GRANTS.items():
        _conceder(bind, ids[chave], perfis_chave)


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    for tabela in (REGISTROS, FECHAMENTOS):
        if bind.execute(sa.text(f"SELECT 1 FROM {tabela} LIMIT 1")).first() is not None:
            raise RuntimeError(f"065 recusa downgrade: há dados em {tabela} (nada é descartado)")
    ids = [p["id"] for p in PERMISSOES]
    bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id IN :m").bindparams(
        sa.bindparam("m", expanding=True)), {"m": ids})
    bind.execute(sa.text("DELETE FROM permissoes WHERE id IN :m").bindparams(sa.bindparam("m", expanding=True)), {"m": ids})
    op.execute(sa.text("ALTER TABLE parametros_ilpi DROP COLUMN balanco_hidrico_medidas"))
    op.execute(sa.text("ALTER TABLE parametros_ilpi DROP COLUMN balanco_hidrico_hora_inicio"))
    op.drop_index("uq_bh_fechamento_vigente", table_name=FECHAMENTOS)
    op.drop_index("ix_bh_fechamento_residente_periodo", table_name=FECHAMENTOS)
    op.drop_table(FECHAMENTOS)
    op.drop_index("uq_bh_registro_substitui", table_name=REGISTROS)
    op.drop_index("ix_bh_registro_residente_ocorrido", table_name=REGISTROS)
    op.drop_table(REGISTROS)
