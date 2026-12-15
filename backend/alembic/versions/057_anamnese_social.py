"""Pós-QA E4.4 (P21, P22): anamnese social versionada.

Tabela ``anamneses_sociais`` no padrão de ``pia_versoes``: uma linha por
versão (``versao`` cresce por residente), nada é sobrescrito. Campos só do que
não existe em outro lugar: com quem residia, motivo do acolhimento, hábitos,
observação cognitiva, acompanhamento médico e considerações. Autor, nome e
registro no conselho (CRESS) gravados na versão, para a ficha impressa (E4.6).
Audição, visão, dentição e fraldas ficam na Enfermagem (P22).

Permissões novas:
- ``anamnese_social:ler``: equipe técnica (Enfermagem, Médico, RT,
  Fisioterapia, Nutrição, Psicologia, Serviço Social) e Gestor.
- ``anamnese_social:registrar``: Serviço Social e Gestor.

Templates e clones, por chave. Downgrade recusa se houver anamnese gravada.

Revision ID: 057_anamnese_social
Revises: 056_representacao_legal
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "057_anamnese_social"
down_revision: Union[str, None] = "056_representacao_legal"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "anamneses_sociais"
EQUIPE_TECNICA = ("ilpi_admin", "enfermagem", "medico", "responsavel_tecnico", "fisioterapeuta", "nutricionista",
                  "psicologo", "assistente_social")
PERMISSOES = (
    {"id": "fac57000-0000-4000-8000-000000000001", "modulo": "anamnese_social", "acao": "ler",
     "chave": "anamnese_social:ler", "descricao": "Ver a anamnese social do residente e suas versões."},
    {"id": "fac57000-0000-4000-8000-000000000002", "modulo": "anamnese_social", "acao": "registrar",
     "chave": "anamnese_social:registrar",
     "descricao": "Registrar nova versão da anamnese social (a anterior fica guardada)."},
)
GRANTS = {
    "anamnese_social:ler": EQUIPE_TECNICA,
    "anamnese_social:registrar": ("assistente_social", "ilpi_admin"),
}


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("057 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"057 exige o template {chave_perfil}; execute as migrations em ordem")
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
        sa.Column("versao", sa.Integer(), nullable=False),
        sa.Column("com_quem_residia", sa.Text(), nullable=True),
        sa.Column("motivo_acolhimento", sa.Text(), nullable=True),
        sa.Column("habitos", sa.Text(), nullable=True),
        sa.Column("observacao_cognitiva", sa.Text(), nullable=True),
        sa.Column("acompanhamento_medico", sa.Text(), nullable=True),
        sa.Column("consideracoes", sa.Text(), nullable=True),
        sa.Column("autor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("autor_nome", sa.String(255), nullable=False),
        sa.Column("autor_registro", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                                name="fk_anamnese_residente", ondelete="RESTRICT"),
        sa.UniqueConstraint("residente_id", "versao", name="uq_anamnese_residente_versao"),
        sa.CheckConstraint("versao >= 1", name="ck_anamnese_versao"),
    )
    op.create_index("ix_anamnese_residente", TABELA, ["ilpi_id", "residente_id"])

    for p in PERMISSOES:
        bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                             "VALUES (:id, :modulo, :acao, :chave, :descricao)"), p)
    ids = {p["chave"]: p["id"] for p in PERMISSOES}
    for chave, perfis_chave in GRANTS.items():
        for perfil_chave in perfis_chave:
            for perfil in _perfis(bind, perfil_chave):
                _conceder(bind, perfil, ids[chave])


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} LIMIT 1")).first():
        raise RuntimeError("057 recusa downgrade: há anamnese social gravada (histórico não é apagado)")
    for p in PERMISSOES:
        bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": p["id"]})
        bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": p["id"]})
    op.drop_index("ix_anamnese_residente", table_name=TABELA)
    op.drop_table(TABELA)
