"""#439 (Fase B, S4.2a): chave da ficha de transferência hospitalar.

Permissão nova ``ficha_transferencia:emitir``: emitir a ficha que acompanha o
residente ao hospital (identificação, grau, alergias, prescrições ativas,
últimos sinais vitais, contatos e dados da ILPI). Não depende das chaves de
cada seção, porque no plantão noturno às vezes só há cuidador (D5).

Concedida a Enfermagem, RT, Médico, Gestor da ILPI (ilpi_admin) e Cuidador,
templates e clones, por chave (padrão 056). Só acréscimos; nenhum dado clínico
muda. Downgrade retira a chave e os vínculos.

Revision ID: 064_ficha_transferencia
Revises: 063_motivo_sob_demanda
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "064_ficha_transferencia"
down_revision: Union[str, None] = "063_motivo_sob_demanda"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PERMISSAO = {
    "id": "fac43900-0000-4000-8000-000000000001", "modulo": "ficha_transferencia", "acao": "emitir",
    "chave": "ficha_transferencia:emitir",
    "descricao": "Emitir a ficha de transferência hospitalar do residente (emissão auditada).",
}
PERFIS = ("enfermagem", "responsavel_tecnico", "medico", "ilpi_admin", "cuidador")


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("064_ficha_transferencia suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def _perfis(bind, chave_perfil):
    perfis = bind.execute(sa.text("SELECT id, ilpi_id FROM perfis WHERE chave = :c"), {"c": chave_perfil}).all()
    if not any(r[1] is None for r in perfis):
        raise RuntimeError(f"064_ficha_transferencia exige o template {chave_perfil}; execute as migrations em ordem")
    return [r[0] for r in perfis]


def upgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    if bind.execute(sa.text("SELECT 1 FROM permissoes WHERE chave = :c"), {"c": PERMISSAO["chave"]}).first():
        raise RuntimeError("064_ficha_transferencia: a chave ficha_transferencia:emitir já existe")
    bind.execute(sa.text("INSERT INTO permissoes (id, modulo, acao, chave, descricao) "
                         "VALUES (:id, :modulo, :acao, :chave, :descricao)"), PERMISSAO)
    for chave_perfil in PERFIS:
        for perfil in _perfis(bind, chave_perfil):
            bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                         {"p": perfil, "m": PERMISSAO["id"]})


def downgrade() -> None:
    bind = op.get_bind()
    _dialeto(bind)
    bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE permissao_id = :m"), {"m": PERMISSAO["id"]})
    bind.execute(sa.text("DELETE FROM permissoes WHERE id = :m"), {"m": PERMISSAO["id"]})
