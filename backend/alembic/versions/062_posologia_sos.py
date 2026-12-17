"""#434 (Fase B, M1): posologia "a cada X horas" e "se necessário" (SOS).

``prescricoes`` ganha o tipo de posologia e os parâmetros de cada tipo:

- ``tipo_posologia``: ``horarios_fixos`` (todo o legado), ``intervalo`` ou
  ``se_necessario``.
- ``intervalo_horas``: só em ``intervalo``, um divisor de 24 (D9). A
  ativação transforma o intervalo em horários fixos; materialização, janela e
  divergências seguem iguais.
- ``sos_indicacao``, ``sos_intervalo_minimo_min`` e ``sos_max_doses_24h``:
  obrigatórios em ``se_necessario`` e vazios nos outros tipos (D11). A
  indicação é texto do prescritor; o sistema não sugere limiar clínico.

``doses_previstas.origem``: ``programada`` (todo o legado) ou ``sob_demanda``.
A dose sob demanda do SOS nasce junto da administração na #435; aqui só o
campo, para que a M2 não precise de outra migration.

Sem recriar tabela (o batch do SQLite reescreveria os índices parciais): no
SQLite cada regra entra como CHECK de coluna (padrão 032/040), e a regra que
cruza colunas fica na última coluna que ela usa; no PostgreSQL, ADD COLUMN e
CHECK nomeado. Downgrade recusa se houver prescrição fora de horários fixos ou
dose sob demanda.

Revision ID: 062_posologia_sos
Revises: 061_agenda_compromissos
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "062_posologia_sos"
down_revision: Union[str, None] = "061_agenda_compromissos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Cópia literal dos CHECKs de models.py: migration não importa a aplicação.
CK_TIPO = "tipo_posologia IN ('horarios_fixos','intervalo','se_necessario')"
CK_INTERVALO = (
    "(tipo_posologia = 'intervalo' AND intervalo_horas IN (1,2,3,4,6,8,12,24)) OR "
    "(tipo_posologia <> 'intervalo' AND intervalo_horas IS NULL)"
)
CK_SOS = (
    "(tipo_posologia = 'se_necessario' AND sos_indicacao IS NOT NULL AND length(trim(sos_indicacao)) > 0 "
    "AND sos_intervalo_minimo_min > 0 AND sos_max_doses_24h > 0) OR "
    "(tipo_posologia <> 'se_necessario' AND sos_indicacao IS NULL AND sos_intervalo_minimo_min IS NULL "
    "AND sos_max_doses_24h IS NULL)"
)
CK_ORIGEM = "origem IN ('programada','sob_demanda')"


def _dialeto(bind) -> str:
    if bind.dialect.name not in ("sqlite", "postgresql"):
        raise RuntimeError("062 suporta somente SQLite e PostgreSQL")
    return bind.dialect.name


def upgrade() -> None:
    bind = op.get_bind()
    if _dialeto(bind) == "sqlite":
        op.execute("ALTER TABLE prescricoes ADD COLUMN tipo_posologia VARCHAR(20) NOT NULL "
                   f"DEFAULT 'horarios_fixos' CONSTRAINT ck_prescricoes_tipo_posologia CHECK ({CK_TIPO})")
        op.execute("ALTER TABLE prescricoes ADD COLUMN intervalo_horas INTEGER "
                   f"CONSTRAINT ck_prescricoes_intervalo CHECK ({CK_INTERVALO})")
        op.execute("ALTER TABLE prescricoes ADD COLUMN sos_indicacao TEXT")
        op.execute("ALTER TABLE prescricoes ADD COLUMN sos_intervalo_minimo_min INTEGER")
        op.execute("ALTER TABLE prescricoes ADD COLUMN sos_max_doses_24h INTEGER "
                   f"CONSTRAINT ck_prescricoes_sos CHECK ({CK_SOS})")
        op.execute("ALTER TABLE doses_previstas ADD COLUMN origem VARCHAR(20) NOT NULL "
                   f"DEFAULT 'programada' CONSTRAINT ck_doses_origem CHECK ({CK_ORIGEM})")
        return
    op.add_column("prescricoes", sa.Column("tipo_posologia", sa.String(20), nullable=False,
                                           server_default="horarios_fixos"))
    op.add_column("prescricoes", sa.Column("intervalo_horas", sa.Integer(), nullable=True))
    op.add_column("prescricoes", sa.Column("sos_indicacao", sa.Text(), nullable=True))
    op.add_column("prescricoes", sa.Column("sos_intervalo_minimo_min", sa.Integer(), nullable=True))
    op.add_column("prescricoes", sa.Column("sos_max_doses_24h", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_prescricoes_tipo_posologia", "prescricoes", CK_TIPO)
    op.create_check_constraint("ck_prescricoes_intervalo", "prescricoes", CK_INTERVALO)
    op.create_check_constraint("ck_prescricoes_sos", "prescricoes", CK_SOS)
    op.add_column("doses_previstas", sa.Column("origem", sa.String(20), nullable=False, server_default="programada"))
    op.create_check_constraint("ck_doses_origem", "doses_previstas", CK_ORIGEM)


def downgrade() -> None:
    bind = op.get_bind()
    dialeto = _dialeto(bind)
    fora = bind.execute(sa.text(
        "SELECT count(*) FROM prescricoes WHERE tipo_posologia <> 'horarios_fixos'")).scalar()
    if fora:
        raise RuntimeError(f"062 recusa downgrade: {fora} prescrições com intervalo ou se necessário")
    sob_demanda = bind.execute(sa.text(
        "SELECT count(*) FROM doses_previstas WHERE origem <> 'programada'")).scalar()
    if sob_demanda:
        raise RuntimeError(f"062 recusa downgrade: {sob_demanda} doses sob demanda")
    if dialeto == "postgresql":
        op.drop_constraint("ck_doses_origem", "doses_previstas", type_="check")
        for nome in ("ck_prescricoes_sos", "ck_prescricoes_intervalo", "ck_prescricoes_tipo_posologia"):
            op.drop_constraint(nome, "prescricoes", type_="check")
    # SQLite: a coluna que carrega um CHECK cruzado sai antes das colunas que ele cita.
    op.execute("ALTER TABLE doses_previstas DROP COLUMN origem")
    for coluna in ("sos_max_doses_24h", "sos_intervalo_minimo_min", "sos_indicacao", "intervalo_horas",
                   "tipo_posologia"):
        op.execute(f"ALTER TABLE prescricoes DROP COLUMN {coluna}")
