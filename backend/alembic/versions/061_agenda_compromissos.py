"""Pós-QA E5.3 (P26): Agenda com criação de compromissos pela equipe multidisciplinar.

Campos novos no compromisso: ``tipo`` (lista fixa da aplicação), ``participantes``
e ``observacao``. Todos opcionais: compromissos antigos seguem válidos.

Permissão nova ``agenda:criar`` (P26, padrão "criar só esses perfis e RT"):
Serviço Social, Fisioterapia, Nutrição, Psicologia e RT (templates e clones).
O Gestor recebe no banco, como toda chave concedível (guarda R2 da 047), mas a
matriz a veta (``security.vedada_ao_perfil``), assim como para Administrativo,
Enfermagem, Médico e Cuidador. Criar deixa de usar ``agenda:gerenciar``, que
segue valendo para concluir e cancelar; os quatro perfis multidisciplinares
passam a ter também ``agenda:gerenciar``, para encerrar o que agendam.

Se o compromisso aparece no plantão (outra metade da P26) não muda: não aparece.

Downgrade recusa se algum compromisso usar os campos novos.

Revision ID: 061_agenda_compromissos
Revises: 060_pais_propostas
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "061_agenda_compromissos"
down_revision: Union[str, None] = "060_pais_propostas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABELA = "agenda_eventos"
CRIAR = {"id": "fac61000-0000-4000-8000-000000000001", "modulo": "agenda", "acao": "criar", "chave": "agenda:criar",
         "descricao": "Criar compromisso na agenda do residente."}
CRIAM = ("assistente_social", "fisioterapeuta", "nutricionista", "psicologo", "responsavel_tecnico", "ilpi_admin")
GERENCIAM = ("assistente_social", "fisioterapeuta", "nutricionista", "psicologo")


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("061 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"061 exige o template {chave_perfil}; execute as migrations em ordem")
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
    with op.batch_alter_table(TABELA) as batch:
        batch.add_column(sa.Column("tipo", sa.String(30), nullable=True))
        batch.add_column(sa.Column("participantes", sa.String(500), nullable=True))
        batch.add_column(sa.Column("observacao", sa.Text(), nullable=True))

    bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                         "VALUES (:id, :modulo, :acao, :chave, :descricao)"), CRIAR)
    _conceder(bind, CRIAR["id"], CRIAM)
    gerenciar = bind.execute(sa.text("SELECT id FROM permissoes WHERE chave = 'agenda:gerenciar'")).scalar()
    if gerenciar is None:
        raise RuntimeError("061 exige a permissão agenda:gerenciar; execute as migrations em ordem")
    _conceder(bind, gerenciar, GERENCIAM)


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text(f"SELECT 1 FROM {TABELA} WHERE tipo IS NOT NULL OR participantes IS NOT NULL "
                            "OR observacao IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("061 recusa downgrade: há compromisso com tipo, participantes ou observação")
    bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": CRIAR["id"]})
    bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": CRIAR["id"]})
    # agenda:gerenciar concedida aos quatro perfis fica: não dá para saber se veio
    # desta migration ou de ajuste manual da ILPI depois dela.
    with op.batch_alter_table(TABELA) as batch:
        batch.drop_column("observacao")
        batch.drop_column("participantes")
        batch.drop_column("tipo")
