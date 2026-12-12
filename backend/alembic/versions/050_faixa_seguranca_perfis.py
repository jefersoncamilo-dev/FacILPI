"""#374 (pós-QA E1.7, P7): perfis clínicos veem a faixa de segurança do residente.

A faixa (alergia grave e grau de dependência oficial) lê as fontes oficiais
``alergias`` e ``graus-dependencia``. Recomendação padrão de P7: todos os
perfis clínicos que abrem o residente. Faltavam:

- ``fisioterapeuta``: ``alergias:ler`` (já tinha ``grau_dependencia:ler``);
- ``psicologo``: ``alergias:ler`` e ``grau_dependencia:ler``.

Administrativo e Serviço Social ficam como estão até a decisão do PO (P7).
Só acréscimos, templates e clones existentes, por chave (padrão 043/047).
Downgrade retira essas chaves desses perfis.

Revision ID: 050_faixa_seguranca_perfis
Revises: 049_limites_sinais_vitais
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "050_faixa_seguranca_perfis"
down_revision: Union[str, None] = "049_limites_sinais_vitais"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GRANTS = {
    "fisioterapeuta": ("alergias:ler",),
    "psicologo": ("alergias:ler", "grau_dependencia:ler"),
}


def _ids(bind) -> dict[str, str]:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("050 suporta somente SQLite e PostgreSQL")
    ids = dict(bind.execute(sa.text("SELECT chave, id FROM permissoes")).all())
    faltando = sorted({c for chaves in GRANTS.values() for c in chaves} - set(ids))
    if faltando:
        raise RuntimeError(f"050 exige as chaves {faltando}; execute as migrations em ordem")
    return ids


def upgrade() -> None:
    bind = op.get_bind()
    ids = _ids(bind)
    for perfil_chave, chaves in GRANTS.items():
        perfis = bind.execute(sa.text("SELECT id FROM perfis WHERE chave = :c"), {"c": perfil_chave}).scalars().all()
        for perfil in perfis:
            atuais = set(bind.execute(sa.text("SELECT permissao_id FROM perfil_permissoes WHERE perfil_id = :p"),
                                      {"p": perfil}).scalars().all())
            for chave in chaves:
                if ids[chave] not in atuais:
                    bind.execute(sa.text("INSERT INTO perfil_permissoes (perfil_id, permissao_id) VALUES (:p, :m)"),
                                 {"p": perfil, "m": ids[chave]})


def downgrade() -> None:
    bind = op.get_bind()
    ids = _ids(bind)
    for perfil_chave, chaves in GRANTS.items():
        for chave in chaves:
            bind.execute(sa.text(
                "DELETE FROM perfil_permissoes WHERE permissao_id = :m "
                "AND perfil_id IN (SELECT id FROM perfis WHERE chave = :c)"), {"m": ids[chave], "c": perfil_chave})
