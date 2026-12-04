"""#339 (PR A): estorno com substituto em avaliacoes e sinais vitais.

Ate aqui ``PUT /avaliacoes/{id}`` sobrescrevia o registro e sinal vital nao
tinha correcao. Passa a valer o contrato de ``administracoes`` (#11, 033): o
original nunca muda de conteudo; e marcado como estornado (quando, quem, motivo)
e pode ser substituido por um registro novo que aponta para ele.

- Colunas ``estornado_em``, ``estornado_por``, ``motivo_estorno`` e
  ``substitui_id`` nas duas tabelas. CHECK: estorno vem completo ou nao vem.
- ``substitui_id`` aponta para a mesma tabela, mesma ILPI e mesmo residente
  (FK composta no PostgreSQL; gatilho no SQLite, que nao recria a tabela) e
  cada registro tem no maximo um substituto (unico parcial).
- D2 (03/12/2026): chaves novas ``avaliacoes:corrigir`` e
  ``sinais_vitais:corrigir`` so para Enfermagem e Responsavel Tecnico (template
  e clones). Cuidador, medico, ilpi_admin e Platform Superuser nao recebem.

Nenhum dado existente e lido ou reescrito: todos nascem "nao estornados".
Downgrade recusa se ja houver estorno (historico nao e apagado) ou vinculo
externo das chaves novas.

Revision ID: 040_estorno_avaliacao_sinal_vital
Revises: 039_auditoria_append_only
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "040_estorno_avaliacao_sinal_vital"
down_revision: Union[str, None] = "039_auditoria_append_only"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELAS = ("avaliacoes", "sinais_vitais")
PERMISSOES = (
    {"id": "fac40000-0000-4000-8000-000000000001", "modulo": "avaliacoes", "acao": "corrigir",
     "chave": "avaliacoes:corrigir", "descricao": "Estornar e substituir avaliacao na ILPI atual."},
    {"id": "fac40000-0000-4000-8000-000000000002", "modulo": "sinais_vitais", "acao": "corrigir",
     "chave": "sinais_vitais:corrigir", "descricao": "Estornar e substituir sinal vital na ILPI atual."},
)
PERFIS = ("enfermagem", "responsavel_tecnico")


ESTORNO_CHECK = (
        "(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) OR "
        "(estornado_em IS NOT NULL AND estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL "
        "AND length(trim(motivo_estorno)) > 0)"
)


MENSAGEM_SUBSTITUTO = "substituto de outro residente ou ILPI"


def _dialeto(bind) -> None:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("040 suporta somente SQLite e PostgreSQL")


def _colunas_sqlite(tabela: str) -> None:
    # Sem batch: recriar a tabela transformaria o FK de ``autor_id`` (029) em
    # restricao de tabela e quebraria o ``DROP COLUMN`` do downgrade da 029.
    # Por isso as regras entram por coluna e o vinculo composto do substituto
    # (mesma ILPI e mesmo residente) por gatilho.
    op.execute(f"ALTER TABLE {tabela} ADD COLUMN estornado_em TIMESTAMP")
    op.execute(f"ALTER TABLE {tabela} ADD COLUMN estornado_por VARCHAR(36) REFERENCES users (id) ON DELETE RESTRICT")
    op.execute(f"ALTER TABLE {tabela} ADD COLUMN substitui_id VARCHAR(36) REFERENCES {tabela} (id) ON DELETE RESTRICT")
    op.execute(f"ALTER TABLE {tabela} ADD COLUMN motivo_estorno TEXT CONSTRAINT ck_{tabela}_estorno CHECK ({ESTORNO_CHECK})")
    for evento in ("INSERT", "UPDATE OF substitui_id, residente_id, ilpi_id"):
        nome = f"{tabela}_substitui_{'ins' if evento == 'INSERT' else 'upd'}"
        op.execute(
            f"CREATE TRIGGER {nome} BEFORE {evento} ON {tabela} "
            f"WHEN NEW.substitui_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM {tabela} o WHERE o.id = NEW.substitui_id "
            f"AND o.ilpi_id IS NEW.ilpi_id AND o.residente_id = NEW.residente_id) "
            f"BEGIN SELECT RAISE(ABORT, '{MENSAGEM_SUBSTITUTO}'); END"
        )


def _colunas_postgresql(tabela: str) -> None:
    op.add_column(tabela, sa.Column("estornado_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column(tabela, sa.Column("estornado_por", sa.String(36), nullable=True))
    op.add_column(tabela, sa.Column("motivo_estorno", sa.Text(), nullable=True))
    op.add_column(tabela, sa.Column("substitui_id", sa.String(36), nullable=True))
    op.create_foreign_key(f"fk_{tabela}_estornado_por", tabela, "users", ["estornado_por"], ["id"], ondelete="RESTRICT")
    op.create_unique_constraint(f"uq_{tabela}_cadeia", tabela, ["id", "ilpi_id", "residente_id"])
    op.create_foreign_key(f"fk_{tabela}_substitui", tabela, tabela,
                          ["substitui_id", "ilpi_id", "residente_id"], ["id", "ilpi_id", "residente_id"], ondelete="RESTRICT")
    op.create_check_constraint(f"ck_{tabela}_estorno", tabela, ESTORNO_CHECK)


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    for tabela in TABELAS:
        if bind.dialect.name == "sqlite":
            _colunas_sqlite(tabela)
        else:
            _colunas_postgresql(tabela)
        op.create_index(f"uq_{tabela}_substitui", tabela, ["substitui_id"], unique=True,
                        sqlite_where=sa.text("substitui_id IS NOT NULL"),
                        postgresql_where=sa.text("substitui_id IS NOT NULL"))

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
    for perfil_chave in PERFIS:
        perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": perfil_chave}).all()
        if not any(r[1] is None for r in perfis):
            raise RuntimeError(f"040 exige o template {perfil_chave}; execute as migrations em ordem")
        for (perfil, _) in perfis:
            for p in PERMISSOES:
                bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                             {"p": perfil, "m": p["id"]})


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    for tabela in TABELAS:
        if bind.execute(sa.text(
                f"SELECT 1 FROM {tabela} WHERE estornado_em IS NOT NULL OR substitui_id IS NOT NULL LIMIT 1")).first():
            raise RuntimeError(f"040 recusa downgrade: ha estorno em {tabela} (historico nao e apagado)")
    for p in PERMISSOES:
        externos = bind.execute(sa.text(
            "SELECT pf.chave FROM perfil_permissoes pp JOIN perfis pf ON pf.id = pp.perfil_id "
            "WHERE pp.permissao_id = :m"), {"m": p["id"]}).scalars().all()
        fora = sorted(set(externos) - set(PERFIS))
        if fora:
            raise RuntimeError(f"040 recusa downgrade: vinculos externos a {p['chave']}: {fora}")
    for p in PERMISSOES:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": p["id"]})
        bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": p["id"]})
    for tabela in TABELAS:
        op.drop_index(f"uq_{tabela}_substitui", table_name=tabela)
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS {tabela}_substitui_ins")
            op.execute(f"DROP TRIGGER IF EXISTS {tabela}_substitui_upd")
            # motivo_estorno primeiro: o CHECK dele cita as outras colunas.
            for coluna in ("motivo_estorno", "substitui_id", "estornado_por", "estornado_em"):
                op.execute(f"ALTER TABLE {tabela} DROP COLUMN {coluna}")
        else:
            op.drop_constraint(f"ck_{tabela}_estorno", tabela, type_="check")
            op.drop_constraint(f"fk_{tabela}_substitui", tabela, type_="foreignkey")
            op.drop_constraint(f"uq_{tabela}_cadeia", tabela, type_="unique")
            op.drop_constraint(f"fk_{tabela}_estornado_por", tabela, type_="foreignkey")
            for coluna in ("substitui_id", "motivo_estorno", "estornado_por", "estornado_em"):
                op.drop_column(tabela, coluna)
