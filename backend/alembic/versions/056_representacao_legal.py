"""Pós-QA E4.3 (D3; P20): representação legal e curatela, versionada.

Tabela ``representacoes_legais``: situação em escolha única, curador ligado a
um familiar já cadastrado, marcações do que ele responde (acompanhamento junto
à ILPI, benefícios e rendimentos, assuntos bancários e "familiar que acompanha
a saúde"), data da decisão, vara ou comarca, número do processo, observações e
documento anexo. Uma vigente por residente (índice único parcial). Mudança
encerra a anterior e cria nova (``substitui_id``), sem sobrescrever.

Permissões novas (regra do item E4.3):
- ``representacao_legal:ler``: a equipe vê quem responde e por quê. Todos os
  perfis padrão que abrem a ficha do residente.
- ``representacao_legal:ler_detalhes``: processo, vara e documentos. Só
  Serviço Social, RT e Gestor.
- ``representacao_legal:registrar``: Serviço Social, RT e Gestor. O
  Administrativo só lê (decisão do PO na revisão da Etapa 4).

E a Assistente Social passa a cadastrar e anexar documentos
(``documentos:criar`` e ``documentos:anexar``), para anexar o termo sem pedir
ajuda a outro perfil.

Templates e clones, por chave. Downgrade recusa se houver representação
gravada; devolve à Assistente Social o estado da 055.

Revision ID: 056_representacao_legal
Revises: 055_requisitos_admissao
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "056_representacao_legal"
down_revision: Union[str, None] = "055_requisitos_admissao"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "representacoes_legais"
VIGENTE = "registro = 'vigente'"
EQUIPE = ("ilpi_admin", "administrativo", "cuidador", "enfermagem", "medico", "responsavel_tecnico",
          "fisioterapeuta", "nutricionista", "psicologo", "assistente_social")
PERMISSOES = (
    {"id": "fac56000-0000-4000-8000-000000000001", "modulo": "representacao_legal", "acao": "ler",
     "chave": "representacao_legal:ler",
     "descricao": "Ver quem responde pelo residente e por quê (representação legal), sem processo nem documentos."},
    {"id": "fac56000-0000-4000-8000-000000000002", "modulo": "representacao_legal", "acao": "ler_detalhes",
     "chave": "representacao_legal:ler_detalhes",
     "descricao": "Ver processo, vara, data da decisão e documentos da representação legal."},
    {"id": "fac56000-0000-4000-8000-000000000003", "modulo": "representacao_legal", "acao": "registrar",
     "chave": "representacao_legal:registrar",
     "descricao": "Registrar a representação legal do residente (nova versão encerra a anterior)."},
)
GRANTS = {
    "representacao_legal:ler": EQUIPE,
    "representacao_legal:ler_detalhes": ("assistente_social", "responsavel_tecnico", "ilpi_admin"),
    "representacao_legal:registrar": ("assistente_social", "responsavel_tecnico", "ilpi_admin"),
}
# Chaves que já existem e que a Assistente Social passa a ter (E4.3).
DOCUMENTOS_SS = ("documentos:criar", "documentos:anexar")


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("056 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"056 exige o template {chave_perfil}; execute as migrations em ordem")
    return [r[0] for r in perfis]


def _conceder(bind, perfil_id, permissao_id) -> None:
    if bind.execute(sa.text("SELECT 1 FROM perfil_permissoes WHERE perfil_id = :p AND permissao_id = :m"),
                    {"p": perfil_id, "m": permissao_id}).first() is None:
        bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                     {"p": perfil_id, "m": permissao_id})


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    op.create_table(
        TABELA,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ilpi_id", sa.String(36), sa.ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("residente_id", sa.String(36), nullable=False),
        sa.Column("situacao", sa.String(20), nullable=False),
        sa.Column("curador_familiar_id", sa.String(36), sa.ForeignKey("familiares.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("responde_acompanhamento", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("responde_beneficios", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("responde_bancario", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("acompanha_saude", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("data_decisao", sa.Date(), nullable=True),
        sa.Column("vara_comarca", sa.String(255), nullable=True),
        sa.Column("numero_processo", sa.String(100), nullable=True),
        sa.Column("observacoes", sa.Text(), nullable=True),
        sa.Column("documento_id", sa.String(36), sa.ForeignKey("documentos.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("registro", sa.String(20), nullable=False, server_default="vigente"),
        sa.Column("substitui_id", sa.String(36), sa.ForeignKey(f"{TABELA}.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("criado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("encerrado_por", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("encerrado_em", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_representacao_residente", ondelete="RESTRICT"),
        sa.CheckConstraint("situacao IN ('nao_tem','tem','em_processo','nao_informado')",
                           name="ck_representacao_situacao"),
        sa.CheckConstraint("registro IN ('vigente','encerrada')", name="ck_representacao_registro"),
        sa.CheckConstraint("registro = 'vigente' OR (encerrado_em IS NOT NULL AND encerrado_por IS NOT NULL)",
                           name="ck_representacao_encerramento"),
        sa.CheckConstraint("situacao != 'tem' OR curador_familiar_id IS NOT NULL", name="ck_representacao_curador"),
    )
    op.create_index("ix_representacao_residente", TABELA, ["ilpi_id", "residente_id"])
    op.create_index("uq_representacao_vigente", TABELA, ["residente_id"], unique=True,
                    sqlite_where=sa.text(VIGENTE), postgresql_where=sa.text(VIGENTE))

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
    ids = {p["chave"]: p["id"] for p in PERMISSOES}
    for chave, perfis_chave in GRANTS.items():
        for perfil_chave in perfis_chave:
            for perfil in _perfis(bind, perfil_chave):
                _conceder(bind, perfil, ids[chave])
    existentes = dict(bind.execute(sa.text("SELECT chave, id FROM permissoes WHERE chave IN :c").bindparams(
        sa.bindparam("c", expanding=True)), {"c": list(DOCUMENTOS_SS)}).all())
    for chave in DOCUMENTOS_SS:
        if chave not in existentes:
            raise RuntimeError(f"056 exige a chave {chave}; execute as migrations em ordem")
        for perfil in _perfis(bind, "assistente_social"):
            _conceder(bind, perfil, existentes[chave])


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("056 recusa downgrade: há representação legal gravada (histórico não é apagado)")
    for p in PERMISSOES:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": p["id"]})
        bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": p["id"]})
    bind.execute(sa.text(
        "DELETE FROM perfil_permissoes WHERE perfil_id IN (SELECT id FROM perfis WHERE chave = 'assistente_social') "
        "AND permissao_id IN (SELECT id FROM permissoes WHERE chave IN :c)").bindparams(
            sa.bindparam("c", expanding=True)), {"c": list(DOCUMENTOS_SS)})
    op.drop_index("uq_representacao_vigente", table_name=TABELA)
    op.drop_index("ix_representacao_residente", table_name=TABELA)
    op.drop_table(TABELA)
