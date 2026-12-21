import uuid
from datetime import datetime, date, timezone
from decimal import Decimal
import sqlalchemy as sa
from sqlalchemy import text, String, Boolean, DateTime, Date, Text, Integer, Float, ForeignKey, func, UniqueConstraint, CheckConstraint, Index, ForeignKeyConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy import Uuid
import uuid as uuid_lib

from .database import Base

# Helper: use String UUID for sqlite compatibility, but sqlalchemy 2 can handle Uuid
# We'll use String(36) for portability across sqlite/postgres.


def gen_uuid():
    return str(uuid_lib.uuid4())


class UtcDateTime(sa.types.TypeDecorator):
    """Data com hora sempre em UTC e sempre com fuso, em SQLite e PostgreSQL (#111).

    O SQLite nao guarda fuso: `DateTime(timezone=True)` volta sem tzinfo e a
    API devolvia o horario sem `Z`, que o navegador lia como hora local (+3 h
    em Brasilia). Na gravacao, horario com fuso e convertido para UTC e horario
    sem fuso e tratado como UTC; na leitura, o valor sem fuso e marcado como
    UTC. No PostgreSQL (`timestamptz`) o comportamento ja era esse. A exibicao
    no fuso da ILPI (America/Sao_Paulo) e feita pelo frontend. O tipo fisico
    nao muda: migrations continuam usando `sa.DateTime(timezone=True)`.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if isinstance(value, datetime):
            return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    exige_troca_senha: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Instituicao(Base):
    __tablename__ = "instituicoes"
    __table_args__ = (
        CheckConstraint(
            "situacao IN ('ativa','rascunho','ILPI_RASCUNHO','ONBOARDING_IN_PROGRESS','READY_FOR_ACTIVATION','ACTIVE','ATIVA','SUSPENSA','INATIVA','suspensa','inativa')",
            name="ck_instituicoes_situacao",
        ),
        CheckConstraint("capacidade IS NULL OR capacidade > 0", name="ck_instituicoes_capacidade_pos"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    razao_social: Mapped[str] = mapped_column(String(255), nullable=False)
    nome_fantasia: Mapped[str] = mapped_column(String(255), nullable=True)
    finalidade: Mapped[str] = mapped_column(String(255), nullable=True)
    cnpj: Mapped[str] = mapped_column(String(18), unique=True, nullable=True)
    endereco: Mapped[str] = mapped_column(Text, nullable=True)
    municipio: Mapped[str] = mapped_column(String(255), nullable=True)
    uf: Mapped[str] = mapped_column(String(2), nullable=True)
    telefone: Mapped[str] = mapped_column(String(20), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=True)
    responsavel_legal: Mapped[str] = mapped_column(String(255), nullable=True)
    responsavel_tecnico: Mapped[str] = mapped_column(String(255), nullable=True)
    capacidade: Mapped[int] = mapped_column(Integer, nullable=True)
    licenca_sanitaria: Mapped[str] = mapped_column(String(100), nullable=True)
    validade_licenca: Mapped[date] = mapped_column(Date, nullable=True)
    fuso_horario: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    situacao: Mapped[str] = mapped_column(String(50), default="ILPI_RASCUNHO", server_default="ILPI_RASCUNHO")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class ResidenteMedico(Base):
    """052 (#383, E2.2/P15): medico que acompanha a residente (vinculo simples).

    Sem vinculo ativo, o perfil Medico nao abre a ficha/prontuario nem prescreve
    para a residente (``vinculo_medico``). Encerrar nao apaga: o historico fica.
    """
    __tablename__ = "residente_medicos"
    __table_args__ = (
        CheckConstraint("situacao IN ('ativo','encerrado')", name="ck_residente_medicos_situacao"),
        Index("ix_residente_medicos_residente", "ilpi_id", "residente_id"),
        Index("uq_residente_medicos_ativo", "residente_id", "funcionario_id", unique=True,
              sqlite_where=text("situacao = 'ativo'"), postgresql_where=text("situacao = 'ativo'")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id", ondelete="RESTRICT"), nullable=False)
    funcionario_id: Mapped[str] = mapped_column(String(36), ForeignKey("funcionarios.id", ondelete="RESTRICT"), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo")
    criado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    encerrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)


class ParametrosIlpi(Base):
    """048 (#372): parametros clinicos/operacionais da ILPI, fora de ``instituicoes``.

    Janela de tolerancia (minutos antes/depois do horario previsto) para dose e
    cuidado. NULL = nao configurada: sem checagem de horario (decisao P5).
    """
    __tablename__ = "parametros_ilpi"
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), primary_key=True)
    janela_dose_antes_min: Mapped[int] = mapped_column(Integer, nullable=True)
    janela_dose_depois_min: Mapped[int] = mapped_column(Integer, nullable=True)
    janela_cuidado_antes_min: Mapped[int] = mapped_column(Integer, nullable=True)
    janela_cuidado_depois_min: Mapped[int] = mapped_column(Integer, nullable=True)
    # 049 (#373, E1.6/P6): faixas por sinal (sinais_limites.LimitesSinais); NULL = sem faixas.
    limites_sinais_vitais: Mapped[dict] = mapped_column(sa.JSON, nullable=True)
    # 055 (pós-QA E4.2/P19): requisitos da admissão; NULL = a ILPI ainda não definiu.
    documentos_obrigatorios_admissao: Mapped[list] = mapped_column(sa.JSON, nullable=True)
    escalas_obrigatorias_admissao: Mapped[list] = mapped_column(sa.JSON, nullable=True)
    grau_obrigatorio_admissao: Mapped[bool] = mapped_column(Boolean, nullable=True)
    # S6.3 (#465): hora local (0–23) em que começa o período de 24 h do balanço hídrico; NULL = 07:00.
    balanco_hidrico_hora_inicio: Mapped[int] = mapped_column(Integer, nullable=True)
    # Medidas rápidas do balanço ([{"nome": "Copo", "volume_ml": 200}, ...]); NULL = nenhuma.
    balanco_hidrico_medidas: Mapped[list] = mapped_column(sa.JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Residente(Base):
    __tablename__ = "residentes"
    __table_args__ = (
        UniqueConstraint("cpf", "instituicao_id", name="uq_residente_cpf_inst"),
        UniqueConstraint("id", "instituicao_id", name="uq_residentes_id_ilpi"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    instituicao_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    nome_social: Mapped[str] = mapped_column(String(255), nullable=True)
    cpf: Mapped[str] = mapped_column(String(14), nullable=True)
    rg: Mapped[str] = mapped_column(String(20), nullable=True)
    cns: Mapped[str] = mapped_column(String(15), nullable=True)
    data_nascimento: Mapped[date] = mapped_column(Date, nullable=False)
    sexo: Mapped[str] = mapped_column(String(10), nullable=True)
    foto: Mapped[str] = mapped_column(Text, nullable=True)
    data_admissao: Mapped[date] = mapped_column(Date, nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="Em admissao")
    grau_dependencia: Mapped[str] = mapped_column(String(50), nullable=True)
    restricoes: Mapped[str] = mapped_column(Text, nullable=True)
    # #344 (D6): texto legado, so leitura (fora do contrato de escrita). Fonte
    # oficial: AlergiaResidente (042).
    alergias: Mapped[str] = mapped_column(Text, nullable=True)
    necessidades_especiais: Mapped[str] = mapped_column(Text, nullable=True)
    observacoes: Mapped[str] = mapped_column(Text, nullable=True)
    # 054 (pós-QA E4.1, D3): dieta à parte das alergias (fonte: AlergiaResidente).
    restricao_alimentar: Mapped[str] = mapped_column(Text, nullable=True)
    # 054 (pós-QA E4.4): identificação civil no cadastro, não na anamnese.
    apelido: Mapped[str] = mapped_column(String(100), nullable=True)
    estado_civil: Mapped[str] = mapped_column(String(30), nullable=True)
    naturalidade: Mapped[str] = mapped_column(String(120), nullable=True)
    profissao: Mapped[str] = mapped_column(String(120), nullable=True)
    cidade_origem: Mapped[str] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Familiar(Base):
    __tablename__ = "familiares"
    __table_args__ = (
        Index("ix_familiares_ilpi_id", "ilpi_id"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_familiares_residente_ilpi",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    cpf: Mapped[str] = mapped_column(String(14), nullable=True)
    parentesco: Mapped[str] = mapped_column(String(50), nullable=True)
    telefone: Mapped[str] = mapped_column(String(20), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=True)
    endereco: Mapped[str] = mapped_column(Text, nullable=True)
    tipo_responsabilidade: Mapped[str] = mapped_column(String(50), nullable=True)
    autorizacao_acesso: Mapped[bool] = mapped_column(Boolean, default=False)
    # 036 (#271): conta do portal da familia, liberada ou bloqueada pela equipe.
    usuario_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, unique=True)
    portal_ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Documento(Base):
    __tablename__ = "documentos"
    __table_args__ = (Index("uq_documentos_id_instituicao", "id", "instituicao_id", unique=True),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=True, index=True)
    instituicao_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True)
    tipo: Mapped[str] = mapped_column(String(100), nullable=False)
    numero: Mapped[str] = mapped_column(String(100), nullable=True)
    # Chave RELATIVA controlada pelo backend (<ilpi_id>/<documento_id>/<uuid>.<ext>).
    # Nunca caminho absoluto, nunca definida pelo cliente (Issue #45).
    arquivo: Mapped[str] = mapped_column(Text, nullable=True)
    arquivo_nome_original: Mapped[str] = mapped_column(String(255), nullable=True)
    arquivo_mime: Mapped[str] = mapped_column(String(127), nullable=True)
    arquivo_tamanho: Mapped[int] = mapped_column(Integer, nullable=True)
    arquivo_hash: Mapped[str] = mapped_column(String(64), nullable=True, index=True)
    anexado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    anexado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    validade: Mapped[date] = mapped_column(Date, nullable=True)
    obrigatorio: Mapped[bool] = mapped_column(Boolean, default=False)
    situacao: Mapped[str] = mapped_column(String(50), default="pendente")
    responsavel_envio: Mapped[str] = mapped_column(String(255), nullable=True)
    # Autoria/timestamp da validação humana (POST /documentos/{id}/validar).
    # Nullable para compatibilidade com documentos legados já validados
    # antes desta coluna existir (grandfathered no gate de Admissão).
    validado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    validado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())

class RepresentacaoLegal(Base):
    """E4.3 (056): representação legal versionada. Mudança encerra a vigente e cria nova."""
    __tablename__ = "representacoes_legais"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_representacao_residente", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('nao_tem','tem','em_processo','nao_informado')",
                        name="ck_representacao_situacao"),
        CheckConstraint("registro IN ('vigente','encerrada')", name="ck_representacao_registro"),
        CheckConstraint("registro = 'vigente' OR (encerrado_em IS NOT NULL AND encerrado_por IS NOT NULL)",
                        name="ck_representacao_encerramento"),
        CheckConstraint("situacao != 'tem' OR curador_familiar_id IS NOT NULL", name="ck_representacao_curador"),
        Index("ix_representacao_residente", "ilpi_id", "residente_id"),
        Index("uq_representacao_vigente", "residente_id", unique=True,
              sqlite_where=sa.text("registro = 'vigente'"), postgresql_where=sa.text("registro = 'vigente'")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False)
    curador_familiar_id: Mapped[str] = mapped_column(String(36), ForeignKey("familiares.id", ondelete="RESTRICT"), nullable=True)
    responde_acompanhamento: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    responde_beneficios: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    responde_bancario: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    acompanha_saude: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    data_decisao: Mapped[date] = mapped_column(Date, nullable=True)
    vara_comarca: Mapped[str] = mapped_column(String(255), nullable=True)
    numero_processo: Mapped[str] = mapped_column(String(100), nullable=True)
    observacoes: Mapped[str] = mapped_column(Text, nullable=True)
    documento_id: Mapped[str] = mapped_column(String(36), ForeignKey("documentos.id", ondelete="RESTRICT"), nullable=True)
    registro: Mapped[str] = mapped_column(String(20), nullable=False, default="vigente", server_default="vigente")
    substitui_id: Mapped[str] = mapped_column(String(36), ForeignKey("representacoes_legais.id", ondelete="RESTRICT"), nullable=True)
    criado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    encerrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)


class AnamneseSocial(Base):
    """E4.4 (057): anamnese social versionada, no padrão de ``pia_versoes``."""
    __tablename__ = "anamneses_sociais"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_anamnese_residente", ondelete="RESTRICT"),
        UniqueConstraint("residente_id", "versao", name="uq_anamnese_residente_versao"),
        CheckConstraint("versao >= 1", name="ck_anamnese_versao"),
        Index("ix_anamnese_residente", "ilpi_id", "residente_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    versao: Mapped[int] = mapped_column(Integer, nullable=False)
    com_quem_residia: Mapped[str] = mapped_column(Text, nullable=True)
    motivo_acolhimento: Mapped[str] = mapped_column(Text, nullable=True)
    habitos: Mapped[str] = mapped_column(Text, nullable=True)
    observacao_cognitiva: Mapped[str] = mapped_column(Text, nullable=True)
    acompanhamento_medico: Mapped[str] = mapped_column(Text, nullable=True)
    consideracoes: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    autor_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    autor_registro: Mapped[str] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class RegistroViolencia(Base):
    """E4.5 (058): registro restrito de violência ou negligência. Correção é estorno."""
    __tablename__ = "registros_violencia"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_violencia_residente", ondelete="RESTRICT"),
        CheckConstraint("tipo IN ('fisica','psicologica','financeira','institucional','outra')", name="ck_violencia_tipo"),
        CheckConstraint("tipo != 'outra' OR tipo_outro IS NOT NULL", name="ck_violencia_outra"),
        CheckConstraint("estornado_em IS NULL OR (estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL)",
                        name="ck_violencia_estorno"),
        Index("ix_violencia_residente", "ilpi_id", "residente_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    tipo_outro: Mapped[str] = mapped_column(String(120), nullable=True)
    ocorrido_em: Mapped[date] = mapped_column(Date, nullable=True)
    houve_denuncia: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    denuncia_detalhe: Mapped[str] = mapped_column(String(500), nullable=True)
    observacao: Mapped[str] = mapped_column(Text, nullable=False)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    autor_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(String(500), nullable=True)


class BalancoHidricoRegistro(Base):
    """S6.3 (#465): entrada ou saída de líquidos em mL. Append-only: corrigir é estornar."""
    __tablename__ = "balanco_hidrico_registros"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_bh_registro_residente", ondelete="RESTRICT"),
        UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_bh_registro_cadeia"),
        ForeignKeyConstraint(["substitui_id", "ilpi_id", "residente_id"],
                             ["balanco_hidrico_registros.id", "balanco_hidrico_registros.ilpi_id",
                              "balanco_hidrico_registros.residente_id"],
                             name="fk_bh_registro_substitui", ondelete="RESTRICT"),
        CheckConstraint("tipo IN ('entrada','saida')", name="ck_bh_registro_tipo"),
        CheckConstraint(
            "(tipo = 'entrada' AND via IN ('oral','enteral','parenteral','outra')) "
            "OR (tipo = 'saida' AND via IN ('diurese','evacuacao','vomito','drenagem','outra'))",
            name="ck_bh_registro_via"),
        CheckConstraint(
            "(sem_medida = false AND volume_ml IS NOT NULL AND volume_ml BETWEEN 1 AND 5000) "
            "OR (sem_medida = true AND tipo = 'saida' AND volume_ml IS NULL)",
            name="ck_bh_registro_volume"),
        CheckConstraint("medida IS NULL OR (sem_medida = false AND volume_ml IS NOT NULL)", name="ck_bh_registro_medida"),
        CheckConstraint(
            "(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) "
            "OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL "
            "AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)",
            name="ck_bh_registro_estorno"),
        Index("ix_bh_registro_residente_ocorrido", "ilpi_id", "residente_id", "ocorrido_em"),
        Index("uq_bh_registro_substitui", "substitui_id", unique=True,
              sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)
    via: Mapped[str] = mapped_column(String(20), nullable=False)
    volume_ml: Mapped[int] = mapped_column(Integer, nullable=True)
    # Nome da medida rápida usada (foto do ato); NULL = mL digitado ou sem medida.
    medida: Mapped[str] = mapped_column(String(40), nullable=True)
    sem_medida: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    ocorrido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    registrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    substitui_id: Mapped[str] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=True)


class BalancoHidricoFechamento(Base):
    """S6.3 (#465): foto dos totais de um período de 24 h. Append-only: reabrir é estornar."""
    __tablename__ = "balanco_hidrico_fechamentos"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_bh_fechamento_residente", ondelete="RESTRICT"),
        CheckConstraint("periodo_fim > periodo_inicio", name="ck_bh_fechamento_periodo"),
        CheckConstraint("total_entrada_ml >= 0 AND total_saida_ml >= 0 AND registros >= 0 AND saidas_sem_medida >= 0 "
                        "AND saidas_sem_medida <= registros AND saldo_ml = total_entrada_ml - total_saida_ml",
                        name="ck_bh_fechamento_totais"),
        CheckConstraint(
            "(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) "
            "OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL "
            "AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)",
            name="ck_bh_fechamento_estorno"),
        Index("ix_bh_fechamento_residente_periodo", "ilpi_id", "residente_id", "periodo_inicio"),
        Index("uq_bh_fechamento_vigente", "residente_id", "periodo_inicio", unique=True,
              sqlite_where=sa.text("estornado_em IS NULL"), postgresql_where=sa.text("estornado_em IS NULL")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    periodo_inicio: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    periodo_fim: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    total_entrada_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    total_saida_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    saldo_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    registros: Mapped[int] = mapped_column(Integer, nullable=False)
    saidas_sem_medida: Mapped[int] = mapped_column(Integer, nullable=False)
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    fechado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    fechado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=True)


class PaisProposta(Base):
    """E5.2 (060, P24): meta ou intervenção que a equipe multidisciplinar propõe ao PAIS.

    Não entra no plano sozinha: a RT aceita (vira item do PAIS em elaboração do
    residente) ou recusa com motivo. Não se edita nem se apaga; a decisão fica.
    """
    __tablename__ = "pais_propostas"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_pais_proposta_residente", ondelete="RESTRICT"),
        CheckConstraint("tipo IN ('meta','intervencao')", name="ck_pais_proposta_tipo"),
        CheckConstraint("situacao IN ('pendente','aceita','recusada')", name="ck_pais_proposta_situacao"),
        CheckConstraint("situacao = 'pendente' OR (decidido_por IS NOT NULL AND decidido_em IS NOT NULL)",
                        name="ck_pais_proposta_decisao"),
        CheckConstraint("situacao != 'recusada' OR motivo_decisao IS NOT NULL", name="ck_pais_proposta_recusa"),
        CheckConstraint("situacao != 'aceita' OR (plano_destino_id IS NOT NULL AND item_id IS NOT NULL)",
                        name="ck_pais_proposta_aceite"),
        Index("ix_pais_proposta_residente", "ilpi_id", "residente_id", "situacao"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    descricao: Mapped[str] = mapped_column(Text, nullable=False)
    justificativa: Mapped[str] = mapped_column(Text, nullable=True)
    indicador: Mapped[str] = mapped_column(String(255), nullable=True)
    valor_esperado: Mapped[str] = mapped_column(String(255), nullable=True)
    prazo: Mapped[date] = mapped_column(Date, nullable=True)
    frequencia: Mapped[str] = mapped_column(String(100), nullable=True)
    horario: Mapped[str] = mapped_column(String(20), nullable=True)
    perfil_responsavel: Mapped[str] = mapped_column(String(100), nullable=True)
    instrucoes: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    autor_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    autor_perfil: Mapped[str] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="pendente", server_default="pendente")
    decidido_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    decidido_por_nome: Mapped[str] = mapped_column(String(255), nullable=True)
    decidido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    motivo_decisao: Mapped[str] = mapped_column(String(500), nullable=True)
    plano_destino_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id", ondelete="RESTRICT"), nullable=True)
    item_id: Mapped[str] = mapped_column(String(36), nullable=True)


class QuartoLeito(Base):
    __tablename__ = "quartos_leitos"
    __table_args__ = (
        ForeignKeyConstraint(
            ["residente_atual_id", "instituicao_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_quartos_residente_ilpi",
        ),
        CheckConstraint("capacidade = 1", name="ck_quartos_leitos_capacidade_1"),
        CheckConstraint(
            "situacao IN ('livre','reservado','bloqueado','manutencao','higienizacao','inativo')",
            name="ck_quartos_leitos_situacao",
        ),
        Index(
            "uq_quartos_leitos_inst_quarto_leito",
            "instituicao_id", "quarto", "leito",
            unique=True,
            sqlite_where=sa.text("unidade IS NULL"),
            postgresql_where=sa.text("unidade IS NULL"),
        ),
        UniqueConstraint(
            "instituicao_id", "unidade", "quarto", "leito",
            name="uq_quartos_leitos_inst_unidade_quarto_leito",
        ),
        Index(
            "uq_quartos_leitos_residente_ativo",
            "instituicao_id", "residente_atual_id",
            unique=True,
            sqlite_where=sa.text("residente_atual_id IS NOT NULL"),
            postgresql_where=sa.text("residente_atual_id IS NOT NULL"),
        ),
        Index("ix_quartos_leitos_ilpi_id", "instituicao_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    instituicao_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    unidade: Mapped[str] = mapped_column(String(100), nullable=True)
    quarto: Mapped[str] = mapped_column(String(50), nullable=False)
    leito: Mapped[str] = mapped_column(String(50), nullable=False)
    capacidade: Mapped[int] = mapped_column(Integer, default=1)
    acessibilidade: Mapped[str] = mapped_column(String(100), nullable=True)
    residente_atual_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="livre")
    data_ocupacao: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class OcupacaoHistorico(Base):
    __tablename__ = "ocupacao_historico"
    __table_args__ = (
        ForeignKeyConstraint(
            ["residente_id", "instituicao_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_ocupacao_hist_residente_ilpi",
        ),
        ForeignKeyConstraint(
            ["quarto_leito_id", "instituicao_id"],
            ["quartos_leitos.id", "quartos_leitos.instituicao_id"],
            name="fk_ocupacao_hist_leito_ilpi",
        ),
        Index("ix_ocupacao_hist_ilpi_residente", "instituicao_id", "residente_id"),
        Index("ix_ocupacao_hist_ilpi_leito", "instituicao_id", "quarto_leito_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    instituicao_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False)
    quarto_leito_id: Mapped[str] = mapped_column(String(36), ForeignKey("quartos_leitos.id"), nullable=False)
    data_entrada: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    data_saida: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    tipo_movimentacao: Mapped[str] = mapped_column(String(50), nullable=False)
    motivo: Mapped[str] = mapped_column(Text, nullable=True)
    usuario_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class ResidenteSaida(Base):
    """N2 (030): saida do residente, append-only; estorno preserva o registro."""
    __tablename__ = "residente_saidas"
    __table_args__ = (
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_residente_saidas_residente_ilpi",
            ondelete="RESTRICT",
        ),
        CheckConstraint("tipo IN ('obito','transferencia','desligamento','retorno_familia')",
                        name="ck_residente_saidas_tipo"),
        CheckConstraint("tipo <> 'obito' OR local_obito IN ('ilpi','hospital')",
                        name="ck_residente_saidas_obito_local"),
        CheckConstraint("tipo <> 'transferencia' OR (destino_tipo IN ('instituicao','hospital') "
                        "AND destino_descricao IS NOT NULL)", name="ck_residente_saidas_transferencia_destino"),
        CheckConstraint("tipo <> 'desligamento' OR motivo_desligamento IN "
                        "('fim_contrato','pedido_familia','pedido_residente','pedido_ilpi')",
                        name="ck_residente_saidas_desligamento_motivo"),
        CheckConstraint("(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) OR "
                        "(estornado_em IS NOT NULL AND estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL)",
                        name="ck_residente_saidas_estorno"),
        Index("ix_residente_saidas_ilpi_residente", "ilpi_id", "residente_id"),
        Index(
            "uq_residente_saidas_vigente",
            "ilpi_id", "residente_id",
            unique=True,
            sqlite_where=sa.text("estornado_em IS NULL"),
            postgresql_where=sa.text("estornado_em IS NULL"),
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    ocorrido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    local_obito: Mapped[str] = mapped_column(String(20), nullable=True)
    destino_tipo: Mapped[str] = mapped_column(String(20), nullable=True)
    destino_descricao: Mapped[str] = mapped_column(String(255), nullable=True)
    motivo_desligamento: Mapped[str] = mapped_column(String(30), nullable=True)
    observacao: Mapped[str] = mapped_column(String(500), nullable=True)
    registrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    registrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(String(500), nullable=True)


class Ausencia(Base):
    __tablename__ = "ausencias"
    __table_args__ = (
        ForeignKeyConstraint(
            ["residente_id", "instituicao_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_ausencias_residente_ilpi",
        ),
        CheckConstraint(
            "tipo IN ('hospitalizacao','saida_temporaria')",
            name="ck_ausencias_tipo",
        ),
        Index(
            "uq_ausencias_ativa_por_residente",
            "instituicao_id", "residente_id",
            unique=True,
            sqlite_where=sa.text("data_fim IS NULL"),
            postgresql_where=sa.text("data_fim IS NULL"),
        ),
        Index("ix_ausencias_ilpi_residente", "instituicao_id", "residente_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    instituicao_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False)
    quarto_leito_id: Mapped[str] = mapped_column(String(36), ForeignKey("quartos_leitos.id"), nullable=True)
    tipo: Mapped[str] = mapped_column(String(50), nullable=False)
    data_inicio: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    data_fim: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    motivo: Mapped[str] = mapped_column(Text, nullable=False)
    observacoes: Mapped[str] = mapped_column(Text, nullable=True)
    usuario_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


# 044 (#354): "calculado" exige o instrumento do catalogo e o resultado;
# "informado" (texto livre, como antes) nao aponta para o catalogo.
ESCORE_ORIGEM_CHECK = (
    "(escore_origem = 'informado' AND instrumento_codigo IS NULL AND instrumento_versao IS NULL) OR "
    "(escore_origem = 'calculado' AND instrumento_codigo IS NOT NULL AND instrumento_versao IS NOT NULL "
    "AND pontuacao IS NOT NULL AND classificacao IS NOT NULL)"
)


class Avaliacao(Base):
    __tablename__ = "avaliacoes"
    __table_args__ = (
        Index("ix_avaliacoes_ilpi_id", "ilpi_id"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_avaliacoes_residente_ilpi",
        ),
        # 040 (#339): estorno + substituto, no contrato de administracoes.
        UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_avaliacoes_cadeia"),
        ForeignKeyConstraint(["substitui_id", "ilpi_id", "residente_id"], ["avaliacoes.id", "avaliacoes.ilpi_id", "avaliacoes.residente_id"], name="fk_avaliacoes_substitui", ondelete="RESTRICT"),
        CheckConstraint("(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)", name="ck_avaliacoes_estorno"),
        Index("uq_avaliacoes_substitui", "substitui_id", unique=True, sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL")),
        # 044 (#354): escore calculado pelo catalogo (codigo + versao) ou informado.
        CheckConstraint(ESCORE_ORIGEM_CHECK, name="ck_avaliacoes_escore_origem"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    tipo: Mapped[str] = mapped_column(String(50), nullable=False)  # Katz, Lawton, etc
    instrumento: Mapped[str] = mapped_column(String(100), nullable=True)
    profissional: Mapped[str] = mapped_column(String(255), nullable=True)
    # 029: autoria por usuario; o texto ao lado segue como foto do nome.
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    respostas: Mapped[str] = mapped_column(Text, nullable=True)  # JSON string
    pontuacao: Mapped[float] = mapped_column(Float, nullable=True)
    classificacao: Mapped[str] = mapped_column(String(100), nullable=True)
    data: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    validade: Mapped[date] = mapped_column(Date, nullable=True)
    observacoes: Mapped[str] = mapped_column(Text, nullable=True)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    substitui_id: Mapped[str] = mapped_column(String(36), nullable=True)
    instrumento_codigo: Mapped[str] = mapped_column(String(30), nullable=True)
    instrumento_versao: Mapped[str] = mapped_column(String(20), nullable=True)
    escore_origem: Mapped[str] = mapped_column(String(20), nullable=False, default="informado", server_default="informado")


class GrauDependencia(Base):
    # F5A-3A2: ÚNICA fonte oficial do grau de dependência. Histórico
    # append-only (ativo/substituido/revogado); no máximo UM ativo por
    # residente (índice único parcial). Residente.grau_dependencia é
    # legado congelado: sem escrita, sem sincronização, sem trigger.
    __tablename__ = "graus_dependencia"
    __table_args__ = (
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_graus_residente_ilpi",
        ),
        CheckConstraint(
            "classificacao IN ('Grau I','Grau II','Grau III')",
            name="ck_graus_classificacao",
        ),
        CheckConstraint(
            "origem IN ('avaliacao','manual','migracao')",
            name="ck_graus_origem",
        ),
        CheckConstraint(
            "situacao IN ('ativo','substituido','revogado')",
            name="ck_graus_situacao",
        ),
        CheckConstraint(
            "(origem = 'avaliacao' AND avaliacao_id IS NOT NULL) "
            "OR (origem IN ('manual','migracao') AND avaliacao_id IS NULL)",
            name="ck_graus_origem_avaliacao",
        ),
        CheckConstraint(
            "(origem = 'migracao' OR confirmado_por IS NOT NULL)",
            name="ck_graus_confirmado_por",
        ),
        Index(
            "uq_graus_ativo_por_residente",
            "residente_id",
            unique=True,
            sqlite_where=sa.text("situacao = 'ativo'"),
            postgresql_where=sa.text("situacao = 'ativo'"),
        ),
        Index("ix_graus_ilpi_residente", "ilpi_id", "residente_id"),
        Index("ix_graus_avaliacao", "avaliacao_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    classificacao: Mapped[str] = mapped_column(String(20), nullable=False)
    sugestao_classificacao: Mapped[str] = mapped_column(String(100), nullable=True)
    origem: Mapped[str] = mapped_column(String(20), nullable=False)
    avaliacao_id: Mapped[str] = mapped_column(String(36), ForeignKey("avaliacoes.id"), nullable=True, index=True)
    justificativa: Mapped[str] = mapped_column(Text, nullable=False)
    confirmado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    confirmado_em: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    validade: Mapped[date] = mapped_column(Date, nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo")
    superseded_by: Mapped[str] = mapped_column(String(36), ForeignKey("graus_dependencia.id"), nullable=True)
    motivo_revogacao: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class PlanoCuidados(Base):
    # D.1: fonte única oficial do planejamento assistencial (PAIS). Filhas
    # pais_necessidades/pais_metas/pais_intervencoes; Tarefa NÃO é fonte.
    # Residente.grau_dependencia nunca é lido aqui (fonte: graus_dependencia
    # ativo). Texto livre legado (responsaveis/revisor/aprovador) preservado
    # para compatibilidade histórica; autoridade clínica é Funcionario ativo
    # do tenant. Sem automação clínica (D.2+).
    __tablename__ = "planos_cuidados"
    __table_args__ = (
        Index("ix_planos_cuidados_ilpi_id", "ilpi_id"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_planos_residente_ilpi",
        ),
        UniqueConstraint("id", "ilpi_id", name="uq_planos_id_ilpi"),
        CheckConstraint(
            "situacao IN ('rascunho','em_elaboracao','em_revisao','aprovado','vigente','encerrado','substituido')",
            name="ck_planos_situacao",
        ),
        Index(
            "uq_planos_vigente_por_residente",
            "residente_id",
            unique=True,
            sqlite_where=sa.text("situacao = 'vigente'"),
            postgresql_where=sa.text("situacao = 'vigente'"),
        ),
        Index("ix_planos_ilpi_residente", "ilpi_id", "residente_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    versao: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    objetivos: Mapped[str] = mapped_column(Text, nullable=True)
    data_inicial: Mapped[date] = mapped_column(Date, nullable=False)
    data_final: Mapped[date] = mapped_column(Date, nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="rascunho", nullable=False)
    responsaveis: Mapped[str] = mapped_column(Text, nullable=True)
    revisor: Mapped[str] = mapped_column(String(255), nullable=True)
    aprovador: Mapped[str] = mapped_column(String(255), nullable=True)
    data_aprovacao: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    revisor_funcionario_id: Mapped[str] = mapped_column(String(36), ForeignKey("funcionarios.id"), nullable=True)
    aprovador_funcionario_id: Mapped[str] = mapped_column(String(36), ForeignKey("funcionarios.id"), nullable=True)
    revisado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    aprovado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    # #473 (068, decisão do PO E5.2): foto do aprovador no ato da aprovação, da identidade
    # autenticada. A troca de RT ou a mudança do cadastro não altera PAIS passados.
    aprovador_snapshot_nome: Mapped[str] = mapped_column(String(255), nullable=True)
    aprovador_snapshot_conselho: Mapped[str] = mapped_column(String(50), nullable=True)
    aprovador_snapshot_numero: Mapped[str] = mapped_column(String(50), nullable=True)
    aprovador_snapshot_uf: Mapped[str] = mapped_column(String(2), nullable=True)
    motivo_encerramento: Mapped[str] = mapped_column(Text, nullable=True)
    encerrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    anterior_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=True)
    motivo_versao: Mapped[str] = mapped_column(Text, nullable=True)
    superseded_by: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=True)
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    # Python-side updated_at: server onupdate expiraria o atributo no flush
    # e quebraria o acesso assíncrono (MissingGreenlet).
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=True)


class PaisNecessidade(Base):
    # D.1: necessidade assistencial do PAIS. origem é referência/evidência
    # (manual/avaliacao/grau_dependencia/intercorrencia) — sem automação.
    __tablename__ = "pais_necessidades"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plano_id", "ilpi_id"],
            ["planos_cuidados.id", "planos_cuidados.ilpi_id"],
            name="fk_pais_necessidades_plano",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "plano_id", name="uq_pais_necessidades_cadeia"),
        CheckConstraint(
            "origem IN ('manual','avaliacao','grau_dependencia','intercorrencia')",
            name="ck_pais_necessidades_origem",
        ),
        CheckConstraint("situacao IN ('ativa','inativa')", name="ck_pais_necessidades_situacao"),
        Index("ix_pais_necessidades_plano", "plano_id"),
        Index("ix_pais_necessidades_ilpi_plano", "ilpi_id", "plano_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    plano_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=False, index=True)
    categoria: Mapped[str] = mapped_column(String(100), nullable=True)
    descricao: Mapped[str] = mapped_column(Text, nullable=False)
    gravidade: Mapped[str] = mapped_column(String(50), nullable=True)
    evidencias: Mapped[str] = mapped_column(Text, nullable=True)
    origem: Mapped[str] = mapped_column(String(50), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativa")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class PaisMeta(Base):
    # D.1: meta assistencial do PAIS. Sem prazo padrão institucional.
    __tablename__ = "pais_metas"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plano_id", "ilpi_id"],
            ["planos_cuidados.id", "planos_cuidados.ilpi_id"],
            name="fk_pais_metas_plano",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "plano_id", name="uq_pais_metas_cadeia"),
        CheckConstraint("situacao IN ('ativa','inativa')", name="ck_pais_metas_situacao"),
        Index("ix_pais_metas_plano", "plano_id"),
        Index("ix_pais_metas_ilpi_plano", "ilpi_id", "plano_id"),
        Index("ix_pais_metas_necessidade", "necessidade_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    plano_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=False, index=True)
    # 053 (E3.6): a necessidade que a meta atende (mesmo plano; conferido na aplicação).
    necessidade_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("pais_necessidades.id", name="fk_pais_metas_necessidade"), nullable=True)
    descricao: Mapped[str] = mapped_column(Text, nullable=False)
    indicador: Mapped[str] = mapped_column(String(255), nullable=True)
    valor_esperado: Mapped[str] = mapped_column(String(255), nullable=True)
    prazo: Mapped[date] = mapped_column(Date, nullable=True)
    responsavel_funcionario_id: Mapped[str] = mapped_column(String(36), ForeignKey("funcionarios.id"), nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativa")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class PaisIntervencao(Base):
    # D.1: intervenção assistencial (intenção). frequencia/horario NÃO geram
    # programação, tarefa, ocorrência ou execução (D.2).
    __tablename__ = "pais_intervencoes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plano_id", "ilpi_id"],
            ["planos_cuidados.id", "planos_cuidados.ilpi_id"],
            name="fk_pais_intervencoes_plano",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "plano_id", name="uq_pais_intervencoes_cadeia"),
        CheckConstraint("situacao IN ('ativa','inativa')", name="ck_pais_intervencoes_situacao"),
        Index("ix_pais_intervencoes_plano", "plano_id"),
        Index("ix_pais_intervencoes_ilpi_plano", "ilpi_id", "plano_id"),
        Index("ix_pais_intervencoes_necessidade", "necessidade_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    plano_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=False, index=True)
    necessidade_id: Mapped[str] = mapped_column(String(36), ForeignKey("pais_necessidades.id"), nullable=True, index=True)
    descricao: Mapped[str] = mapped_column(Text, nullable=False)
    frequencia: Mapped[str] = mapped_column(String(100), nullable=True)
    horario: Mapped[str] = mapped_column(String(20), nullable=True)
    perfil_responsavel: Mapped[str] = mapped_column(String(100), nullable=True)
    profissional_designado_id: Mapped[str] = mapped_column(String(36), ForeignKey("funcionarios.id"), nullable=True)
    prioridade: Mapped[str] = mapped_column(String(20), nullable=True)
    instrucoes: Mapped[str] = mapped_column(Text, nullable=True)
    # #417 (059): qual refeição é, para o "Quanto comeu"; lista fixa validada na API.
    refeicao: Mapped[str] = mapped_column(String(20), nullable=True)
    # S6.1 (#464, 066): tipo do cuidado; decide os campos rápidos da execução. Lista fixa na API.
    tipo_cuidado: Mapped[str] = mapped_column(String(30), nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativa")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class ProgramacaoCuidado(Base):
    # D.2: programação operacional de uma Intervenção do PAIS vigente.
    # Horários fixos confirmados por ação humana; texto livre de
    # frequencia/horario da Intervenção é só intenção, nunca regra.
    __tablename__ = "programacoes_cuidado"
    __table_args__ = (
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_progcuidado_residente",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["plano_id", "ilpi_id"],
            ["planos_cuidados.id", "planos_cuidados.ilpi_id"],
            name="fk_progcuidado_plano",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["intervencao_id", "ilpi_id", "plano_id"],
            ["pais_intervencoes.id", "pais_intervencoes.ilpi_id", "pais_intervencoes.plano_id"],
            name="fk_progcuidado_intervencao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_progcuidado_cadeia"),
        CheckConstraint("situacao IN ('ativa','cancelada')", name="ck_progcuidado_situacao"),
        Index("ix_progcuidado_ilpi_residente", "ilpi_id", "residente_id"),
        Index("ix_progcuidado_intervencao", "intervencao_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    plano_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=False, index=True)
    intervencao_id: Mapped[str] = mapped_column(String(36), ForeignKey("pais_intervencoes.id"), nullable=False, index=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    horarios: Mapped[list] = mapped_column(sa.JSON, nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)
    vigencia_inicio: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    vigencia_fim: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    cobertura_ate: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    perfil_responsavel: Mapped[str] = mapped_column(String(100), nullable=True)
    funcionario_designado_id: Mapped[str] = mapped_column(String(36), ForeignKey("funcionarios.id"), nullable=True)
    prioridade: Mapped[str] = mapped_column(String(20), nullable=False, default="media")
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativa")
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=True)


class OcorrenciaCuidado(Base):
    # D.2: ocorrência prevista persistida. pendente/atrasada são DERIVADOS
    # (projeção); nunca colunas. Sem em_execucao/concluida/recusada/omitida.
    __tablename__ = "ocorrencias_cuidado"
    __table_args__ = (
        ForeignKeyConstraint(
            ["programacao_id", "ilpi_id", "residente_id"],
            ["programacoes_cuidado.id", "programacoes_cuidado.ilpi_id", "programacoes_cuidado.residente_id"],
            name="fk_ocorr_programacao",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "residente_id", "programacao_id", name="uq_ocorr_cadeia"),
        UniqueConstraint("programacao_id", "previsto_em", name="uq_ocorr_programacao_horario"),
        CheckConstraint("situacao IN ('prevista','cancelada')", name="ck_ocorr_situacao"),
        CheckConstraint(
            "(situacao = 'prevista' AND cancelado_em IS NULL AND cancelado_por IS NULL AND motivo_cancelamento IS NULL) "
            "OR (situacao = 'cancelada' AND cancelado_em IS NOT NULL AND cancelado_por IS NOT NULL "
            "AND motivo_cancelamento IS NOT NULL AND length(trim(motivo_cancelamento)) > 0)",
            name="ck_ocorr_cancelamento",
        ),
        Index("ix_ocorr_ilpi_residente_previsto", "ilpi_id", "residente_id", "previsto_em"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    plano_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=False, index=True)
    intervencao_id: Mapped[str] = mapped_column(String(36), ForeignKey("pais_intervencoes.id"), nullable=False, index=True)
    programacao_id: Mapped[str] = mapped_column(String(36), ForeignKey("programacoes_cuidado.id"), nullable=False, index=True)
    previsto_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="prevista")
    cancelado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    cancelado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    motivo_cancelamento: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class ExecucaoCuidado(Base):
    # D.2: execução append-only. Correção = estorno + substituto.
    __tablename__ = "execucoes_cuidado"
    __table_args__ = (
        ForeignKeyConstraint(
            ["ocorrencia_id", "ilpi_id", "residente_id", "programacao_id"],
            ["ocorrencias_cuidado.id", "ocorrencias_cuidado.ilpi_id", "ocorrencias_cuidado.residente_id", "ocorrencias_cuidado.programacao_id"],
            name="fk_exec_ocorrencia",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "residente_id", "programacao_id", "ocorrencia_id", name="uq_exec_cadeia"),
        ForeignKeyConstraint(
            ["substitui_id", "ilpi_id", "residente_id", "programacao_id", "ocorrencia_id"],
            ["execucoes_cuidado.id", "execucoes_cuidado.ilpi_id", "execucoes_cuidado.residente_id", "execucoes_cuidado.programacao_id", "execucoes_cuidado.ocorrencia_id"],
            name="fk_exec_substitui",
            ondelete="RESTRICT",
        ),
        CheckConstraint("resultado IN ('executada','recusada','omitida')", name="ck_exec_resultado"),
        CheckConstraint(
            "resultado = 'executada' OR (justificativa IS NOT NULL AND length(trim(justificativa)) > 0)",
            name="ck_exec_justificativa",
        ),
        CheckConstraint(
            "(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) "
            "OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL "
            "AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)",
            name="ck_exec_estorno",
        ),
        # G4 (032, D6): quanto da refeicao foi consumido; opcional.
        CheckConstraint("percentual_consumido IS NULL OR percentual_consumido IN (0, 25, 50, 75, 100)",
                        name="ck_exec_percentual"),
        Index("uq_exec_ocorrencia_vigente", "ocorrencia_id", unique=True, sqlite_where=sa.text("estornado_em IS NULL"), postgresql_where=sa.text("estornado_em IS NULL")),
        Index("uq_exec_substitui", "substitui_id", unique=True, sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL")),
        Index("ix_exec_ilpi_residente_ocorrido", "ilpi_id", "residente_id", "ocorrido_em"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    programacao_id: Mapped[str] = mapped_column(String(36), ForeignKey("programacoes_cuidado.id"), nullable=False, index=True)
    ocorrencia_id: Mapped[str] = mapped_column(String(36), ForeignKey("ocorrencias_cuidado.id"), nullable=False, index=True)
    resultado: Mapped[str] = mapped_column(String(20), nullable=False)
    ocorrido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    registrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())
    executor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    justificativa: Mapped[str] = mapped_column(Text, nullable=True)
    percentual_consumido: Mapped[int] = mapped_column(Integer, nullable=True)
    # S6.1 (#464, 066): campos rápidos do tipo de cuidado, validados pela API (cuidado_detalhes).
    detalhes: Mapped[dict] = mapped_column(sa.JSON, nullable=True)
    # 048 (#372): divergencias confirmadas no registro (ex.: ["antecipada"]) e a justificativa.
    divergencias: Mapped[list] = mapped_column(sa.JSON, nullable=True)
    justificativa_divergencia: Mapped[str] = mapped_column(Text, nullable=True)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    substitui_id: Mapped[str] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Tarefa(Base):
    __tablename__ = "tarefas"
    __table_args__ = (
        Index("ix_tarefas_ilpi_id", "ilpi_id"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_tarefas_residente_ilpi",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    plano_id: Mapped[str] = mapped_column(String(36), ForeignKey("planos_cuidados.id"), nullable=True)
    descricao: Mapped[str] = mapped_column(String(500), nullable=False)
    horario_previsto: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    horario_realizado: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    prioridade: Mapped[str] = mapped_column(String(20), default="media")
    responsavel: Mapped[str] = mapped_column(String(255), nullable=True)
    executor: Mapped[str] = mapped_column(String(255), nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="Pendente")  # Pendente, Concluída, etc
    justificativa: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Medicamento(Base):
    __tablename__ = "medicamentos"
    __table_args__ = (UniqueConstraint("id", "ilpi_id", name="uq_medicamentos_id_ilpi"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    principio_ativo: Mapped[str] = mapped_column(String(255), nullable=True)
    apresentacao: Mapped[str] = mapped_column(String(100), nullable=True)
    concentracao: Mapped[str] = mapped_column(String(100), nullable=True)
    unidade: Mapped[str] = mapped_column(String(50), nullable=True)
    lote: Mapped[str] = mapped_column(String(50), nullable=True)
    validade: Mapped[date] = mapped_column(Date, nullable=True)
    fabricante: Mapped[str] = mapped_column(String(255), nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="ativo")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Prescricao(Base):
    __tablename__ = "prescricoes"
    __table_args__ = (
        Index("ix_prescricoes_ilpi_id", "ilpi_id"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_prescricoes_residente_ilpi",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_prescricoes_id_ilpi_residente"),
        ForeignKeyConstraint(["medicamento_id", "ilpi_id"], ["medicamentos.id", "medicamentos.ilpi_id"], name="fk_prescricoes_medicamento_ilpi", ondelete="RESTRICT"),
        ForeignKeyConstraint(["anterior_id", "ilpi_id", "residente_id"], ["prescricoes.id", "prescricoes.ilpi_id", "prescricoes.residente_id"], name="fk_prescricoes_anterior", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('rascunho','ativa','suspensa','substituida','encerrada')", name="ck_prescricoes_situacao"),
        Index("uq_prescricoes_anterior", "anterior_id", unique=True, sqlite_where=sa.text("anterior_id IS NOT NULL"), postgresql_where=sa.text("anterior_id IS NOT NULL")),
        Index("ix_prescricoes_ilpi_residente_inicio", "ilpi_id", "residente_id", "inicio"),
        # 062 (#434): posologia por tipo; os parametros de cada tipo so existem nele.
        CheckConstraint("tipo_posologia IN ('horarios_fixos','intervalo','se_necessario')",
                        name="ck_prescricoes_tipo_posologia"),
        CheckConstraint("(tipo_posologia = 'intervalo' AND intervalo_horas IN (1,2,3,4,6,8,12,24)) OR "
                        "(tipo_posologia <> 'intervalo' AND intervalo_horas IS NULL)",
                        name="ck_prescricoes_intervalo"),
        CheckConstraint("(tipo_posologia = 'se_necessario' AND sos_indicacao IS NOT NULL "
                        "AND length(trim(sos_indicacao)) > 0 AND sos_intervalo_minimo_min > 0 "
                        "AND sos_max_doses_24h > 0) OR (tipo_posologia <> 'se_necessario' "
                        "AND sos_indicacao IS NULL AND sos_intervalo_minimo_min IS NULL "
                        "AND sos_max_doses_24h IS NULL)",
                        name="ck_prescricoes_sos"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    medicamento_id: Mapped[str] = mapped_column(String(36), ForeignKey("medicamentos.id"), nullable=False)
    prescritor: Mapped[str] = mapped_column(String(255), nullable=False)
    dose: Mapped[str] = mapped_column(String(50), nullable=False)
    via: Mapped[str] = mapped_column(String(50), nullable=True)
    frequencia: Mapped[str] = mapped_column(String(50), nullable=True)
    horarios: Mapped[str] = mapped_column(String(255), nullable=True)
    inicio: Mapped[date] = mapped_column(Date, nullable=False)
    termino: Mapped[date] = mapped_column(Date, nullable=True)
    orientacoes: Mapped[str] = mapped_column(Text, nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="rascunho", nullable=False)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    prescritor_nome: Mapped[str] = mapped_column(String(255), nullable=True)
    prescritor_categoria: Mapped[str] = mapped_column(String(50), nullable=True)
    prescritor_conselho: Mapped[str] = mapped_column(String(50), nullable=True)
    prescritor_numero: Mapped[str] = mapped_column(String(50), nullable=True)
    prescritor_uf: Mapped[str] = mapped_column(String(2), nullable=True)
    unidade: Mapped[str] = mapped_column(String(50), nullable=True)
    medicamento_snapshot: Mapped[dict] = mapped_column(sa.JSON, nullable=True)
    anterior_id: Mapped[str] = mapped_column(String(36), nullable=True)
    motivo_versao: Mapped[str] = mapped_column(Text, nullable=True)
    ativado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    ativado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    suspenso_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    suspenso_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    motivo_suspensao: Mapped[str] = mapped_column(Text, nullable=True)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    encerrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    motivo_encerramento: Mapped[str] = mapped_column(Text, nullable=True)
    substituido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    # 062 (#434): "a cada X horas" vira horarios fixos na ativacao; o SOS nao tem horario.
    tipo_posologia: Mapped[str] = mapped_column(String(20), nullable=False, default="horarios_fixos",
                                                server_default="horarios_fixos")
    intervalo_horas: Mapped[int] = mapped_column(Integer, nullable=True)
    sos_indicacao: Mapped[str] = mapped_column(Text, nullable=True)
    sos_intervalo_minimo_min: Mapped[int] = mapped_column(Integer, nullable=True)
    sos_max_doses_24h: Mapped[int] = mapped_column(Integer, nullable=True)


class ProgramacaoMedicacao(Base):
    __tablename__ = "programacoes_medicacao"
    __table_args__ = (
        ForeignKeyConstraint(["prescricao_id", "ilpi_id", "residente_id"], ["prescricoes.id", "prescricoes.ilpi_id", "prescricoes.residente_id"], name="fk_programacoes_prescricao", ondelete="RESTRICT"),
        UniqueConstraint("id", "ilpi_id", "residente_id", "prescricao_id", name="uq_programacoes_cadeia"),
        UniqueConstraint("prescricao_id", name="uq_programacoes_prescricao"),
        CheckConstraint("situacao IN ('ativa','cancelada')", name="ck_programacoes_situacao"),
        Index("ix_programacoes_ilpi_residente_inicio", "ilpi_id", "residente_id", "vigencia_inicio"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    prescricao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    horarios: Mapped[list] = mapped_column(sa.JSON, nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)
    vigencia_inicio: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    vigencia_fim: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    cobertura_ate: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativa", server_default="ativa")
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())


class DosePrevista(Base):
    __tablename__ = "doses_previstas"
    __table_args__ = (
        ForeignKeyConstraint(["programacao_id", "ilpi_id", "residente_id", "prescricao_id"], ["programacoes_medicacao.id", "programacoes_medicacao.ilpi_id", "programacoes_medicacao.residente_id", "programacoes_medicacao.prescricao_id"], name="fk_doses_programacao", ondelete="RESTRICT"),
        UniqueConstraint("id", "ilpi_id", "residente_id", "prescricao_id", name="uq_doses_cadeia"),
        UniqueConstraint("programacao_id", "previsto_em", name="uq_doses_programacao_horario"),
        CheckConstraint("situacao IN ('prevista','cancelada')", name="ck_doses_situacao"),
        Index("ix_doses_ilpi_residente_previsto", "ilpi_id", "residente_id", "previsto_em"),
        # 062 (#434): a dose do SOS nasce com a administracao (#435), nunca da programacao.
        CheckConstraint("origem IN ('programada','sob_demanda')", name="ck_doses_origem"),
        # 063 (#435): o motivo de dar o SOS naquela hora e da dose, nao do registro.
        CheckConstraint("(origem = 'sob_demanda' AND motivo_sob_demanda IS NOT NULL "
                        "AND length(trim(motivo_sob_demanda)) > 0) OR "
                        "(origem <> 'sob_demanda' AND motivo_sob_demanda IS NULL)",
                        name="ck_doses_motivo_sob_demanda"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    prescricao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    programacao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    previsto_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="prevista", server_default="prevista")
    cancelado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    cancelado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_cancelamento: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())
    origem: Mapped[str] = mapped_column(String(20), nullable=False, default="programada", server_default="programada")
    motivo_sob_demanda: Mapped[str] = mapped_column(Text, nullable=True)


class Administracao(Base):
    __tablename__ = "administracoes"
    __table_args__ = (
        ForeignKeyConstraint(["dose_prevista_id", "ilpi_id", "residente_id", "prescricao_id"], ["doses_previstas.id", "doses_previstas.ilpi_id", "doses_previstas.residente_id", "doses_previstas.prescricao_id"], name="fk_administracoes_dose", ondelete="RESTRICT"),
        UniqueConstraint("id", "ilpi_id", "residente_id", "prescricao_id", "dose_prevista_id", name="uq_administracoes_cadeia"),
        ForeignKeyConstraint(["substitui_id", "ilpi_id", "residente_id", "prescricao_id", "dose_prevista_id"], ["administracoes.id", "administracoes.ilpi_id", "administracoes.residente_id", "administracoes.prescricao_id", "administracoes.dose_prevista_id"], name="fk_administracoes_substitui", ondelete="RESTRICT"),
        CheckConstraint("resultado IN ('administrada','recusada','omitida')", name="ck_administracoes_resultado"),
        CheckConstraint("quantidade_realizada IS NULL OR quantidade_realizada > 0", name="ck_administracoes_quantidade"),
        CheckConstraint("resultado <> 'administrada' OR quantidade_realizada IS NOT NULL", name="ck_administracoes_quantidade_obrigatoria"),
        CheckConstraint("resultado = 'administrada' OR (justificativa IS NOT NULL AND length(trim(justificativa)) > 0)", name="ck_administracoes_justificativa"),
        CheckConstraint("(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)", name="ck_administracoes_estorno"),
        Index("uq_administracoes_dose_vigente", "dose_prevista_id", unique=True, sqlite_where=sa.text("estornado_em IS NULL"), postgresql_where=sa.text("estornado_em IS NULL")),
        Index("uq_administracoes_substitui", "substitui_id", unique=True, sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL")),
        Index("ix_administracoes_ilpi_residente_ocorrido", "ilpi_id", "residente_id", "ocorrido_em"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    prescricao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    dose_prevista_id: Mapped[str] = mapped_column(String(36), nullable=False)
    resultado: Mapped[str] = mapped_column(String(20), nullable=False)
    ocorrido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    registrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())
    executor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    quantidade_realizada: Mapped[Decimal] = mapped_column(sa.Numeric(14, 4), nullable=True)
    justificativa: Mapped[str] = mapped_column(Text, nullable=True)
    # 048 (#372): divergencias confirmadas (quantidade, antecipada, atrasada) e a justificativa.
    divergencias: Mapped[list] = mapped_column(sa.JSON, nullable=True)
    justificativa_divergencia: Mapped[str] = mapped_column(Text, nullable=True)
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    substitui_id: Mapped[str] = mapped_column(String(36), nullable=True)


class SinalVital(Base):
    __tablename__ = "sinais_vitais"
    __table_args__ = (
        Index("ix_sinais_vitais_ilpi_id", "ilpi_id"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_sinais_residente_ilpi",
        ),
        # 040 (#339): estorno + substituto, no contrato de administracoes.
        UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_sinais_vitais_cadeia"),
        ForeignKeyConstraint(["substitui_id", "ilpi_id", "residente_id"], ["sinais_vitais.id", "sinais_vitais.ilpi_id", "sinais_vitais.residente_id"], name="fk_sinais_vitais_substitui", ondelete="RESTRICT"),
        CheckConstraint("(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)", name="ck_sinais_vitais_estorno"),
        Index("uq_sinais_vitais_substitui", "substitui_id", unique=True, sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    temperatura: Mapped[float] = mapped_column(Float, nullable=True)
    pressao_sistolica: Mapped[int] = mapped_column(Integer, nullable=True)
    pressao_diastolica: Mapped[int] = mapped_column(Integer, nullable=True)
    frequencia_cardiaca: Mapped[int] = mapped_column(Integer, nullable=True)
    frequencia_respiratoria: Mapped[int] = mapped_column(Integer, nullable=True)
    saturacao: Mapped[int] = mapped_column(Integer, nullable=True)
    glicemia: Mapped[float] = mapped_column(Float, nullable=True)
    peso: Mapped[float] = mapped_column(Float, nullable=True)
    profissional: Mapped[str] = mapped_column(String(255), nullable=True)
    # 029: autoria por usuario; o texto ao lado segue como foto do nome.
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    data: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    substitui_id: Mapped[str] = mapped_column(String(36), nullable=True)


class Intercorrencia(Base):
    __tablename__ = "intercorrencias"
    __table_args__ = (
        Index("ix_intercorrencias_ilpi_id", "ilpi_id"),
        Index("ix_intercorrencias_ilpi_residente_ocorrido", "ilpi_id", "residente_id", "ocorrido_em"),
        ForeignKeyConstraint(
            ["residente_id", "ilpi_id"],
            ["residentes.id", "residentes.instituicao_id"],
            name="fk_intercorrencias_residente_ilpi",
        ),
        # 041 (#339, D1 = b): estorno + substituto, no contrato de administracoes.
        UniqueConstraint("id", "ilpi_id", "residente_id", name="uq_intercorrencias_cadeia"),
        ForeignKeyConstraint(["substitui_id", "ilpi_id", "residente_id"], ["intercorrencias.id", "intercorrencias.ilpi_id", "intercorrencias.residente_id"], name="fk_intercorrencias_substitui", ondelete="RESTRICT"),
        CheckConstraint("(estornado_em IS NULL AND estornado_por IS NULL AND motivo_estorno IS NULL) OR (estornado_em IS NOT NULL AND estornado_por IS NOT NULL AND motivo_estorno IS NOT NULL AND length(trim(motivo_estorno)) > 0)", name="ck_intercorrencias_estorno"),
        Index("uq_intercorrencias_substitui", "substitui_id", unique=True, sqlite_where=sa.text("substitui_id IS NOT NULL"), postgresql_where=sa.text("substitui_id IS NOT NULL")),
        # 067 (#438, D1): categoria enumerada do evento; o legado fica 'outra'.
        CheckConstraint("categoria IN ('queda','lesao_pressao','infeccao','broncoaspiracao','evasao','outra')", name="ck_intercorrencias_categoria"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    tipo: Mapped[str] = mapped_column(String(100), nullable=False)
    categoria: Mapped[str] = mapped_column(String(30), nullable=False, default="outra", server_default="outra")
    gravidade: Mapped[str] = mapped_column(String(50), nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="aberta")
    sbar_situacao: Mapped[str] = mapped_column(Text, nullable=True)
    sbar_contexto: Mapped[str] = mapped_column(Text, nullable=True)
    sbar_avaliacao: Mapped[str] = mapped_column(Text, nullable=True)
    sbar_recomendacao: Mapped[str] = mapped_column(Text, nullable=True)
    providencia: Mapped[str] = mapped_column(Text, nullable=True)
    desfecho: Mapped[str] = mapped_column(Text, nullable=True)
    responsavel: Mapped[str] = mapped_column(String(255), nullable=True)
    # 029: autoria por usuario; o texto ao lado segue como foto do nome.
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    # Par ocorrido_em/registrado_em de D.2/C.5: `ocorrido_em` e quando o evento
    # aconteceu (pode ser retroativo) e `data` e quando o registro foi criado.
    # `data` nao foi renomeada para `registrado_em` neste BUILD.
    ocorrido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    data: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    substitui_id: Mapped[str] = mapped_column(String(36), nullable=True)


class Alerta(Base):
    __tablename__ = "alertas"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    instituicao_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True)
    residente_id: Mapped[str] = mapped_column(String(36), ForeignKey("residentes.id"), nullable=True)
    origem: Mapped[str] = mapped_column(String(100), nullable=True)
    tipo: Mapped[str] = mapped_column(String(50), nullable=False)
    gravidade: Mapped[str] = mapped_column(String(20), nullable=True)
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    responsavel: Mapped[str] = mapped_column(String(255), nullable=True)
    prazo: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    situacao: Mapped[str] = mapped_column(String(50), default="Ativo")
    resolucao: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class TransicaoAdminClinico(Base):
    """#15 (034, D3): prazo, por ILPI, da carencia das escritas clinicas do ilpi_admin."""
    __tablename__ = "transicao_admin_clinico"
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="CASCADE"), primary_key=True)
    prazo: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())


# ===== FASE 1 — Novos modelos multi-tenant / auditoria / tokens =====

class BootstrapState(Base):
    __tablename__ = "bootstrap_state"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('UNINITIALIZED','PLATFORM_BOOTSTRAPPED','FIRST_PASSWORD_CHANGED','ILPI_CREATED','ONBOARDING_IN_PROGRESS','ONBOARDING_COMPLETED')",
            name="ck_bootstrap_estado",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    estado: Mapped[str] = mapped_column(String(40), nullable=False, default="UNINITIALIZED")
    platform_bootstrapped_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    first_password_changed_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    ilpi_created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    onboarding_started_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    onboarding_completed_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    atualizado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Perfil(Base):
    __tablename__ = "perfis"
    __table_args__ = (
        UniqueConstraint("chave", "ilpi_id", name="uq_perfil_chave_ilpi"),
        CheckConstraint("escopo IN ('global','ilpi')", name="ck_perfil_escopo"),
        CheckConstraint("situacao IN ('ativo','inativo')", name="ck_perfil_situacao"),
        Index("ix_perfis_ilpi_id", "ilpi_id"),
        Index("ix_perfis_chave", "chave"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    chave: Mapped[str] = mapped_column(String(100), nullable=False)
    descricao: Mapped[str] = mapped_column(Text, nullable=True)
    escopo: Mapped[str] = mapped_column(String(10), nullable=False, default="ilpi")
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Permissao(Base):
    __tablename__ = "permissoes"
    __table_args__ = (
        UniqueConstraint("chave", name="uq_permissao_chave"),
        UniqueConstraint("modulo", "acao", name="uq_permissao_modulo_acao"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    modulo: Mapped[str] = mapped_column(String(100), nullable=False)
    acao: Mapped[str] = mapped_column(String(100), nullable=False)
    chave: Mapped[str] = mapped_column(String(200), nullable=False)
    descricao: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class PerfilPermissao(Base):
    __tablename__ = "perfil_permissoes"
    perfil_id: Mapped[str] = mapped_column(String(36), ForeignKey("perfis.id", ondelete="CASCADE"), primary_key=True)
    permissao_id: Mapped[str] = mapped_column(String(36), ForeignKey("permissoes.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Funcionario(Base):
    __tablename__ = "funcionarios"
    __table_args__ = (
        UniqueConstraint("cpf", "ilpi_id", name="uq_funcionario_cpf_ilpi"),
        UniqueConstraint("ilpi_id", "usuario_id", name="uq_funcionario_ilpi_usuario"),
        CheckConstraint("situacao IN ('ativo','afastado','inativo')", name="ck_funcionario_situacao"),
        Index("ix_funcionarios_ilpi_id", "ilpi_id"),
        Index("ix_funcionarios_usuario_id", "usuario_id"),
        Index("ix_funcionarios_cpf", "cpf"),
        Index("uq_funcionarios_id_ilpi", "id", "ilpi_id", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False, index=True)
    usuario_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    cpf: Mapped[str] = mapped_column(String(14), nullable=True)
    telefone: Mapped[str] = mapped_column(String(20), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=True)
    cargo: Mapped[str] = mapped_column(String(100), nullable=True)
    profissao: Mapped[str] = mapped_column(String(100), nullable=True)
    conselho_profissional: Mapped[str] = mapped_column(String(50), nullable=True)
    numero_conselho: Mapped[str] = mapped_column(String(50), nullable=True)
    uf_conselho: Mapped[str] = mapped_column(String(2), nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


CATEGORIAS_ASSISTENCIAIS = ("cuidador", "tecnico_enfermagem", "enfermeiro", "outra", "nao_assistencial")


class FuncionarioCategoria(Base):
    """046 (#362, D5): categoria assistencial do funcionario, para o dimensionamento.

    Uma linha por funcionario (mesma ILPI pela FK composta). Descreve; nao concede
    permissao. Sem linha = sem categoria. Mudancas auditadas.
    """
    __tablename__ = "funcionario_categorias"
    __table_args__ = (
        ForeignKeyConstraint(["funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_funcionario_categorias_funcionario_ilpi", ondelete="RESTRICT"),
        CheckConstraint("categoria IN ('cuidador','tecnico_enfermagem','enfermeiro','outra','nao_assistencial')",
                        name="ck_funcionario_categorias_categoria"),
        Index("ix_funcionario_categorias_ilpi", "ilpi_id"),
    )
    funcionario_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    categoria: Mapped[str] = mapped_column(String(30), nullable=False)
    atualizado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class RegraDimensionamento(Base):
    """046 (#362, D2): regra de dimensionamento da ILPI, versionada.

    Uma versao ``ativa`` por ILPI; gravar outra marca a anterior ``substituida``.
    Nada e editado nem apagado. Os valores sao dado da ILPI (RT), nao do codigo.
    """
    __tablename__ = "regras_dimensionamento"
    __table_args__ = (
        UniqueConstraint("ilpi_id", "versao", name="uq_regras_dimensionamento_versao"),
        CheckConstraint("situacao IN ('ativa','substituida')", name="ck_regras_dimensionamento_situacao"),
        CheckConstraint("(situacao = 'ativa') = (substituida_em IS NULL)", name="ck_regras_dimensionamento_substituicao"),
        CheckConstraint("length(trim(referencia_normativa)) > 0 AND length(trim(justificativa)) > 0",
                        name="ck_regras_dimensionamento_textos"),
        Index("uq_regras_dimensionamento_ativa", "ilpi_id", unique=True,
              sqlite_where=sa.text("situacao = 'ativa'"), postgresql_where=sa.text("situacao = 'ativa'")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    versao: Mapped[int] = mapped_column(Integer, nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativa")
    regra: Mapped[dict] = mapped_column(sa.JSON, nullable=False)
    referencia_normativa: Mapped[str] = mapped_column(Text, nullable=False)
    justificativa: Mapped[str] = mapped_column(Text, nullable=False)
    criado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    substituida_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)


class Admissao(Base):
    # D.3: somente processo. situacao e a unica maquina de estados;
    # pessoa, documentos, avaliacoes, ocupacao e PAIS continuam nas fontes.
    __tablename__ = "admissoes"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_admissoes_id_ilpi"),
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_admissoes_residente", ondelete="RESTRICT"),
        ForeignKeyConstraint(["responsavel_funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"], name="fk_admissoes_responsavel", ondelete="RESTRICT"),
        ForeignKeyConstraint(["contrato_documento_id", "ilpi_id"], ["documentos.id", "documentos.instituicao_id"], name="fk_admissoes_contrato", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('pre_cadastro','triagem','documentacao','avaliacoes','contrato','quarto_leito','pais','concluida','cancelada','desistencia')", name="ck_admissoes_situacao"),
        CheckConstraint("lock_version >= 0", name="ck_admissoes_version"),
        CheckConstraint("situacao != 'concluida' OR concluida_em IS NOT NULL", name="ck_admissoes_conclusao"),
        CheckConstraint("situacao != 'cancelada' OR (cancelada_em IS NOT NULL AND length(trim(motivo_cancelamento)) > 0 AND motivo_cancelamento IS NOT NULL)", name="ck_admissoes_cancelamento"),
        CheckConstraint("situacao != 'desistencia' OR (desistencia_em IS NOT NULL AND length(trim(motivo_desistencia)) > 0 AND motivo_desistencia IS NOT NULL)", name="ck_admissoes_desistencia"),
        Index("ix_admissoes_ilpi_situacao", "ilpi_id", "situacao"),
        Index("uq_admissoes_residente_processo", "ilpi_id", "residente_id", unique=True,
              sqlite_where=sa.text("situacao NOT IN ('cancelada','desistencia')"),
              postgresql_where=sa.text("situacao NOT IN ('cancelada','desistencia')")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    situacao: Mapped[str] = mapped_column(String(30), nullable=False, default="pre_cadastro")
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    responsavel_funcionario_id: Mapped[str] = mapped_column(String(36), nullable=True)
    iniciada_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    concluida_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    cancelada_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    desistencia_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    motivo_cancelamento: Mapped[str] = mapped_column(Text, nullable=True)
    motivo_desistencia: Mapped[str] = mapped_column(Text, nullable=True)
    contrato_registrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    contrato_documento_id: Mapped[str] = mapped_column(String(36), nullable=True)
    avaliacoes_requeridas: Mapped[list] = mapped_column(sa.JSON, nullable=False, default=list)
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, default=lambda: datetime.now(timezone.utc))


class AdmissaoHistorico(Base):
    __tablename__ = "admissao_historico"
    __table_args__ = (
        ForeignKeyConstraint(["admissao_id", "ilpi_id"], ["admissoes.id", "admissoes.ilpi_id"], name="fk_admissao_historico_processo", ondelete="RESTRICT"),
        UniqueConstraint("admissao_id", "lock_version", name="uq_admissao_historico_version"),
        Index("ix_admissao_historico_ilpi_processo", "ilpi_id", "admissao_id"),
        CheckConstraint("lock_version >= 0", name="ck_admissao_historico_version"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    admissao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    etapa_origem: Mapped[str] = mapped_column(String(30), nullable=True)
    etapa_destino: Mapped[str] = mapped_column(String(30), nullable=False)
    acao: Mapped[str] = mapped_column(String(50), nullable=False)
    motivo: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    lock_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False, server_default=func.now())


class UsuarioIlpiPerfil(Base):
    __tablename__ = "usuario_ilpi_perfis"
    __table_args__ = (
        UniqueConstraint("usuario_id", "ilpi_id", "perfil_id", name="uq_usuario_ilpi_perfil"),
        CheckConstraint("situacao IN ('ativo','inativo')", name="ck_usuario_ilpi_perfil_situacao"),
        Index("ix_usuario_ilpi_perfis_usuario", "usuario_id"),
        Index("ix_usuario_ilpi_perfis_ilpi", "ilpi_id"),
        Index("ix_usuario_ilpi_perfis_perfil", "perfil_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    usuario_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="CASCADE"), nullable=True, index=True)
    perfil_id: Mapped[str] = mapped_column(String(36), ForeignKey("perfis.id", ondelete="CASCADE"), nullable=False, index=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="ativo")
    data_inicial: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    data_final: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Auditoria(Base):
    __tablename__ = "auditoria"
    __table_args__ = (
        Index("ix_auditoria_ilpi_entidade", "ilpi_id", "entidade"),
        Index("ix_auditoria_created_at", "created_at"),
        Index("ix_auditoria_usuario", "usuario_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    usuario_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    acao: Mapped[str] = mapped_column(String(100), nullable=False)
    entidade: Mapped[str] = mapped_column(String(100), nullable=True)
    registro_id: Mapped[str] = mapped_column(String(36), nullable=True)
    valores_anteriores: Mapped[str] = mapped_column(Text, nullable=True)  # JSON string, Text para compat SQLite/PG
    valores_posteriores: Mapped[str] = mapped_column(Text, nullable=True)
    ip: Mapped[str] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_refresh_token_hash"),
        UniqueConstraint("jti", name="uq_refresh_jti"),
        Index("ix_refresh_user_family", "user_id", "token_family"),
        Index("ix_refresh_expires", "expires_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    jti: Mapped[str] = mapped_column(String(36), nullable=False)
    token_family: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=True, index=True)
    perfil_id: Mapped[str] = mapped_column(String(36), ForeignKey("perfis.id"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    replaced_by: Mapped[str] = mapped_column(String(36), ForeignKey("refresh_tokens.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    ip: Mapped[str] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str] = mapped_column(Text, nullable=True)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_password_reset_token_hash"),
        Index("ix_pwd_reset_user", "user_id"),
        Index("ix_pwd_reset_expires", "expires_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    used_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


# ---- Camada Operacional, Fase 2A (#120): estrutura operacional ----
# Responsabilidade operacional NAO e permissao: nada aqui concede acesso.
# Vigencias sao append-only: a unica alteracao e gravar fim_em, uma vez.


class AreaOperacional(Base):
    """Organizacao operacional da ILPI (ala, setor, unidade, grupo).

    Nao e QuartoLeito.unidade (texto livre do leito): a area e cadastrada e os
    leitos sao vinculados a ela com vigencia (AreaLeito).
    """

    __tablename__ = "areas_operacionais"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_areas_operacionais_id_ilpi"),
        UniqueConstraint("ilpi_id", "nome", name="uq_areas_operacionais_nome"),
        CheckConstraint("tipo IN ('ala','setor','unidade','grupo')", name="ck_areas_operacionais_tipo"),
        CheckConstraint("situacao IN ('ativa','inativa')", name="ck_areas_operacionais_situacao"),
        Index("ix_areas_operacionais_ilpi_id", "ilpi_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False, default="ala")
    descricao: Mapped[str] = mapped_column(Text, nullable=True)
    situacao: Mapped[str] = mapped_column(String(10), nullable=False, default="ativa")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class AreaLeito(Base):
    """Leito pertence a area durante [inicio_em, fim_em). No maximo uma area ativa por leito."""

    __tablename__ = "area_leitos"
    __table_args__ = (
        ForeignKeyConstraint(["area_id", "ilpi_id"], ["areas_operacionais.id", "areas_operacionais.ilpi_id"],
                             name="fk_area_leitos_area", ondelete="RESTRICT"),
        ForeignKeyConstraint(["quarto_leito_id", "ilpi_id"], ["quartos_leitos.id", "quartos_leitos.instituicao_id"],
                             name="fk_area_leitos_leito", ondelete="RESTRICT"),
        CheckConstraint("fim_em IS NULL OR fim_em >= inicio_em", name="ck_area_leitos_vigencia"),
        Index("uq_area_leitos_leito_ativo", "quarto_leito_id", unique=True,
              sqlite_where=sa.text("fim_em IS NULL"), postgresql_where=sa.text("fim_em IS NULL")),
        Index("ix_area_leitos_ilpi_area", "ilpi_id", "area_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    area_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quarto_leito_id: Mapped[str] = mapped_column(String(36), nullable=False)
    inicio_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    fim_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    criado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Turno(Base):
    """Modelo de turno (horas locais no fuso da ILPI; fim < inicio cruza a meia-noite)."""

    __tablename__ = "turnos"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_turnos_id_ilpi"),
        UniqueConstraint("ilpi_id", "nome", name="uq_turnos_nome"),
        CheckConstraint("situacao IN ('ativo','inativo')", name="ck_turnos_situacao"),
        CheckConstraint("hora_inicio != hora_fim", name="ck_turnos_horas"),
        Index("ix_turnos_ilpi_id", "ilpi_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    nome: Mapped[str] = mapped_column(String(60), nullable=False)
    hora_inicio: Mapped[str] = mapped_column(String(5), nullable=False)
    hora_fim: Mapped[str] = mapped_column(String(5), nullable=False)
    situacao: Mapped[str] = mapped_column(String(10), nullable=False, default="ativo")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class Plantao(Base):
    """Plantao REAL: quem efetivamente esta/esteve trabalhando, de inicio_em a fim_em."""

    __tablename__ = "plantoes"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_plantoes_id_ilpi"),
        ForeignKeyConstraint(["funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_plantoes_funcionario", ondelete="RESTRICT"),
        ForeignKeyConstraint(["turno_id", "ilpi_id"], ["turnos.id", "turnos.ilpi_id"],
                             name="fk_plantoes_turno", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('em_andamento','encerrado')", name="ck_plantoes_situacao"),
        CheckConstraint("(situacao = 'em_andamento' AND fim_em IS NULL) OR "
                        "(situacao = 'encerrado' AND fim_em IS NOT NULL AND fim_em >= inicio_em)",
                        name="ck_plantoes_vigencia"),
        Index("uq_plantoes_funcionario_ativo", "ilpi_id", "funcionario_id", unique=True,
              sqlite_where=sa.text("situacao = 'em_andamento'"), postgresql_where=sa.text("situacao = 'em_andamento'")),
        Index("ix_plantoes_ilpi_inicio", "ilpi_id", "inicio_em"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    funcionario_id: Mapped[str] = mapped_column(String(36), nullable=False)
    turno_id: Mapped[str] = mapped_column(String(36), nullable=True)
    inicio_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    fim_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="em_andamento")
    iniciado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Responsabilidade(Base):
    """Por qual area o profissional responde, durante [inicio_em, fim_em). Append-only.

    Mais de um profissional pode responder pela mesma area ao mesmo tempo; o
    mesmo profissional nao tem duas vigencias abertas na mesma area. "Quem
    respondia no instante T" e sempre consultado aqui (fonte unica).
    """

    __tablename__ = "responsabilidades"
    __table_args__ = (
        ForeignKeyConstraint(["plantao_id", "ilpi_id"], ["plantoes.id", "plantoes.ilpi_id"],
                             name="fk_responsabilidades_plantao", ondelete="RESTRICT"),
        ForeignKeyConstraint(["funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_responsabilidades_funcionario", ondelete="RESTRICT"),
        ForeignKeyConstraint(["area_id", "ilpi_id"], ["areas_operacionais.id", "areas_operacionais.ilpi_id"],
                             name="fk_responsabilidades_area", ondelete="RESTRICT"),
        CheckConstraint("motivo_fim IS NULL OR motivo_fim IN ('fim_plantao','transferencia','ajuste')",
                        name="ck_responsabilidades_motivo"),
        CheckConstraint("(fim_em IS NULL AND motivo_fim IS NULL) OR "
                        "(fim_em IS NOT NULL AND motivo_fim IS NOT NULL AND fim_em >= inicio_em)",
                        name="ck_responsabilidades_vigencia"),
        Index("uq_responsabilidades_aberta", "area_id", "funcionario_id", unique=True,
              sqlite_where=sa.text("fim_em IS NULL"), postgresql_where=sa.text("fim_em IS NULL")),
        Index("ix_responsabilidades_ilpi_area_inicio", "ilpi_id", "area_id", "inicio_em"),
        Index("ix_responsabilidades_plantao", "plantao_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    plantao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    funcionario_id: Mapped[str] = mapped_column(String(36), nullable=False)
    area_id: Mapped[str] = mapped_column(String(36), nullable=False)
    inicio_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    fim_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    motivo_fim: Mapped[str] = mapped_column(String(20), nullable=True)
    criado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class Escala(Base):
    """Escala PLANEJADA (#122): quem deveria trabalhar, quando e onde.

    O plantao REAL continua em Plantao; quando nasce desta escala, ``plantao_id``
    registra o vinculo. Ausencia e cancelamento sao situacoes (historico fica).
    """

    __tablename__ = "escalas"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_escalas_id_ilpi"),
        ForeignKeyConstraint(["funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_escalas_funcionario", ondelete="RESTRICT"),
        ForeignKeyConstraint(["turno_id", "ilpi_id"], ["turnos.id", "turnos.ilpi_id"],
                             name="fk_escalas_turno", ondelete="RESTRICT"),
        ForeignKeyConstraint(["area_id", "ilpi_id"], ["areas_operacionais.id", "areas_operacionais.ilpi_id"],
                             name="fk_escalas_area", ondelete="RESTRICT"),
        ForeignKeyConstraint(["substitui_escala_id", "ilpi_id"], ["escalas.id", "escalas.ilpi_id"],
                             name="fk_escalas_substitui", ondelete="RESTRICT"),
        ForeignKeyConstraint(["plantao_id", "ilpi_id"], ["plantoes.id", "plantoes.ilpi_id"],
                             name="fk_escalas_plantao", ondelete="RESTRICT"),
        CheckConstraint("plantao_id IS NULL OR situacao = 'prevista'", name="ck_escalas_plantao_prevista"),
        CheckConstraint("fim_previsto > inicio_previsto", name="ck_escalas_periodo"),
        CheckConstraint("tipo IN ('regular','substituicao','cobertura')", name="ck_escalas_tipo"),
        CheckConstraint("situacao IN ('prevista','ausente','cancelada')", name="ck_escalas_situacao"),
        CheckConstraint("(tipo = 'substituicao') = (substitui_escala_id IS NOT NULL)", name="ck_escalas_substituicao"),
        CheckConstraint("situacao = 'prevista' OR (motivo IS NOT NULL AND length(trim(motivo)) > 0)",
                        name="ck_escalas_motivo"),
        Index("ix_escalas_ilpi_inicio", "ilpi_id", "inicio_previsto"),
        Index("ix_escalas_funcionario", "ilpi_id", "funcionario_id", "inicio_previsto"),
        Index("uq_escalas_substituicao", "substitui_escala_id", unique=True,
              sqlite_where=sa.text("substitui_escala_id IS NOT NULL AND situacao != 'cancelada'"),
              postgresql_where=sa.text("substitui_escala_id IS NOT NULL AND situacao != 'cancelada'")),
        Index("uq_escalas_plantao", "plantao_id", unique=True,
              sqlite_where=sa.text("plantao_id IS NOT NULL"), postgresql_where=sa.text("plantao_id IS NOT NULL")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    funcionario_id: Mapped[str] = mapped_column(String(36), nullable=False)
    turno_id: Mapped[str] = mapped_column(String(36), nullable=True)
    area_id: Mapped[str] = mapped_column(String(36), nullable=True)
    inicio_previsto: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    fim_previsto: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False, default="regular")
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="prevista")
    substitui_escala_id: Mapped[str] = mapped_column(String(36), nullable=True)
    plantao_id: Mapped[str] = mapped_column(String(36), nullable=True)
    motivo: Mapped[str] = mapped_column(Text, nullable=True)
    criado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    atualizado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class AlertaEstado(Base):
    """Estado persistente do alerta (#123): o que a equipe fez, por episodio.

    Nunca cria nem mantem alerta: a projecao (id estavel) decide se a situacao
    existe; quando deixa de gerar o id, o estado aberto vira ``resolvido`` pela
    fonte — ou ``expirado`` (#132), se cuidado/dose saiu da janela de 24 h sem
    registro, ou ``encerrado`` (#173), se o residente saiu da ILPI. Um estado
    aberto por (ILPI, alerta_id); fechado, fica como historico.
    """

    __tablename__ = "alerta_estados"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_alerta_estados_residente", ondelete="RESTRICT"),
        ForeignKeyConstraint(["assumido_por_funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_alerta_estados_funcionario", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('assumido','em_atendimento','resolvido','liberado','expirado','encerrado')",
                        name="ck_alerta_estados_situacao"),
        CheckConstraint(
            "(situacao IN ('assumido','em_atendimento') AND encerrado_em IS NULL AND encerramento IS NULL) OR "
            "(situacao = 'resolvido' AND encerramento = 'fonte' AND encerrado_em IS NOT NULL) OR "
            "(situacao = 'liberado' AND encerramento = 'liberado' AND encerrado_em IS NOT NULL) OR "
            "(situacao = 'expirado' AND encerramento = 'janela' AND encerrado_em IS NOT NULL) OR "
            "(situacao = 'encerrado' AND encerramento = 'saida' AND encerrado_em IS NOT NULL)",
            name="ck_alerta_estados_encerramento"),
        CheckConstraint("situacao != 'em_atendimento' OR em_atendimento_em IS NOT NULL", name="ck_alerta_estados_atendimento"),
        Index("uq_alerta_estados_aberto", "ilpi_id", "alerta_id", unique=True,
              sqlite_where=sa.text("situacao IN ('assumido','em_atendimento')"),
              postgresql_where=sa.text("situacao IN ('assumido','em_atendimento')")),
        Index("ix_alerta_estados_ilpi_situacao", "ilpi_id", "situacao"),
        Index("ix_alerta_estados_ilpi_alerta", "ilpi_id", "alerta_id", "assumido_em"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    alerta_id: Mapped[str] = mapped_column(String(255), nullable=False)
    regra: Mapped[str] = mapped_column(String(64), nullable=False)
    referencia_id: Mapped[str] = mapped_column(String(36), nullable=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=True)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False)
    assumido_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    assumido_por_funcionario_id: Mapped[str] = mapped_column(String(36), nullable=True)
    assumido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    em_atendimento_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    encerrado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    encerrado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    encerramento: Mapped[str] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), onupdate=func.now())


class PassagemPlantao(Base):
    """Passagem de plantao (#125): REGISTRO do que foi comunicado, nao fonte de fatos clinicos."""

    __tablename__ = "passagens_plantao"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_passagens_plantao_id_ilpi"),
        ForeignKeyConstraint(["plantao_id", "ilpi_id"], ["plantoes.id", "plantoes.ilpi_id"],
                             name="fk_passagens_plantao", ondelete="RESTRICT"),
        ForeignKeyConstraint(["area_id", "ilpi_id"], ["areas_operacionais.id", "areas_operacionais.ilpi_id"],
                             name="fk_passagens_area", ondelete="RESTRICT"),
        ForeignKeyConstraint(["entregue_por_funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_passagens_entregue_funcionario", ondelete="RESTRICT"),
        ForeignKeyConstraint(["recebida_por_funcionario_id", "ilpi_id"], ["funcionarios.id", "funcionarios.ilpi_id"],
                             name="fk_passagens_recebida_funcionario", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('entregue','recebida')", name="ck_passagens_situacao"),
        CheckConstraint("(situacao = 'entregue' AND recebida_em IS NULL AND recebida_por IS NULL) OR "
                        "(situacao = 'recebida' AND recebida_em IS NOT NULL AND recebida_por IS NOT NULL)",
                        name="ck_passagens_recebimento"),
        CheckConstraint("janela_fim >= janela_inicio", name="ck_passagens_janela"),
        Index("ix_passagens_ilpi_situacao", "ilpi_id", "situacao", "entregue_em"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    plantao_id: Mapped[str] = mapped_column(String(36), nullable=True)
    area_id: Mapped[str] = mapped_column(String(36), nullable=True)
    janela_inicio: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    janela_fim: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="entregue")
    entregue_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    entregue_por_funcionario_id: Mapped[str] = mapped_column(String(36), nullable=True)
    entregue_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    recebida_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    recebida_por_funcionario_id: Mapped[str] = mapped_column(String(36), nullable=True)
    recebida_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class PassagemItem(Base):
    """Item da passagem: o que foi dito (titulo/texto) e para onde aponta (origem)."""

    __tablename__ = "passagem_itens"
    __table_args__ = (
        ForeignKeyConstraint(["passagem_id", "ilpi_id"], ["passagens_plantao.id", "passagens_plantao.ilpi_id"],
                             name="fk_passagem_itens_passagem", ondelete="RESTRICT"),
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_passagem_itens_residente", ondelete="RESTRICT"),
        CheckConstraint("origem IN ('alerta','intercorrencia','atividade','ausencia','observacao')", name="ck_passagem_itens_origem"),
        CheckConstraint("categoria IS NULL OR categoria IN ('assistencial','comportamento','familia_visitas','estrutura_materiais','outro')",
                        name="ck_passagem_itens_categoria"),
        CheckConstraint("origem != 'observacao' OR (categoria IS NOT NULL AND texto IS NOT NULL AND length(trim(texto)) > 0)",
                        name="ck_passagem_itens_observacao"),
        Index("ix_passagem_itens_passagem", "passagem_id", "ordem"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id"), nullable=False)
    passagem_id: Mapped[str] = mapped_column(String(36), nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False)
    origem: Mapped[str] = mapped_column(String(20), nullable=False)
    alerta_id: Mapped[str] = mapped_column(String(255), nullable=True)
    regra: Mapped[str] = mapped_column(String(64), nullable=True)
    referencia_id: Mapped[str] = mapped_column(String(36), nullable=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=True)
    gravidade: Mapped[str] = mapped_column(String(20), nullable=True)
    natureza: Mapped[str] = mapped_column(String(20), nullable=True)
    titulo: Mapped[str] = mapped_column(String(255), nullable=False)
    previsto_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    categoria: Mapped[str] = mapped_column(String(30), nullable=True)
    texto: Mapped[str] = mapped_column(String(280), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now())


class AgendaEvento(Base):
    __tablename__ = "agenda_eventos"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_agenda_residente", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('agendado','realizado','cancelado')", name="ck_agenda_situacao"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    motivo: Mapped[str] = mapped_column(String(255), nullable=False)
    especialidade: Mapped[str] = mapped_column(String(100), nullable=True)
    profissional: Mapped[str] = mapped_column(String(255), nullable=True)
    local: Mapped[str] = mapped_column(String(255), nullable=True)
    inicio_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="agendado", server_default="agendado")
    resultado: Mapped[str] = mapped_column(Text, nullable=True)
    motivo_cancelamento: Mapped[str] = mapped_column(Text, nullable=True)
    # 061 (pós-QA E5.3): tipo da lista da aplicação, quem participa e observação.
    tipo: Mapped[str] = mapped_column(String(30), nullable=True)
    participantes: Mapped[str] = mapped_column(String(500), nullable=True)
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class AtendimentoMultidisciplinar(Base):
    __tablename__ = "atendimentos_multidisciplinares"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_atendimento_residente", ondelete="RESTRICT"),
        CheckConstraint("area IN ('fisioterapia','nutricao','psicologia','servico_social','enfermagem')", name="ck_atendimento_area"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    area: Mapped[str] = mapped_column(String(30), nullable=False)
    ocorrido_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    evolucao: Mapped[str] = mapped_column(Text, nullable=False)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    autor_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    estornado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    estornado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_estorno: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class PiaVersao(Base):
    __tablename__ = "pia_versoes"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_pia_residente", ondelete="RESTRICT"),
        UniqueConstraint("residente_id", "versao", name="uq_pia_residente_versao"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    versao: Mapped[int] = mapped_column(Integer, nullable=False)
    informacoes_gerais: Mapped[str] = mapped_column(Text, nullable=True)
    institucionalizacao: Mapped[str] = mapped_column(Text, nullable=True)
    habitos_interesses: Mapped[str] = mapped_column(Text, nullable=True)
    apoio_social: Mapped[str] = mapped_column(Text, nullable=True)
    financas: Mapped[str] = mapped_column(Text, nullable=True)
    historico_saude: Mapped[str] = mapped_column(Text, nullable=True)
    planejamento_individual: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    autor_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class EstoqueItem(Base):
    __tablename__ = "estoque_itens"
    __table_args__ = (
        UniqueConstraint("id", "ilpi_id", name="uq_estoque_itens_id_ilpi"),
        UniqueConstraint("ilpi_id", "nome", name="uq_estoque_itens_nome"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    nome: Mapped[str] = mapped_column(String(255), nullable=False)
    categoria: Mapped[str] = mapped_column(String(100), nullable=True)
    unidade: Mapped[str] = mapped_column(String(50), nullable=False)
    estoque_minimo: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    localizacao: Mapped[str] = mapped_column(String(255), nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class EstoqueMovimento(Base):
    __tablename__ = "estoque_movimentos"
    __table_args__ = (
        ForeignKeyConstraint(["item_id", "ilpi_id"], ["estoque_itens.id", "estoque_itens.ilpi_id"], name="fk_movimento_item", ondelete="RESTRICT"),
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_movimento_residente", ondelete="RESTRICT"),
        CheckConstraint("tipo IN ('entrada','saida')", name="ck_movimento_tipo"),
        CheckConstraint("quantidade > 0", name="ck_movimento_quantidade"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    item_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(10), nullable=False)
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False)
    lote: Mapped[str] = mapped_column(String(50), nullable=True)
    validade: Mapped[date] = mapped_column(Date, nullable=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=True)
    motivo: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class Mensalidade(Base):
    __tablename__ = "mensalidades"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_mensalidade_residente", ondelete="RESTRICT"),
        CheckConstraint("situacao IN ('aberta','paga','cancelada')", name="ck_mensalidade_situacao"),
        CheckConstraint("valor_centavos > 0", name="ck_mensalidade_valor"),
        Index("uq_mensalidade_vigente", "residente_id", "competencia", unique=True,
              sqlite_where=text("situacao <> 'cancelada'"), postgresql_where=text("situacao <> 'cancelada'")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    competencia: Mapped[str] = mapped_column(String(7), nullable=False)
    valor_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    vencimento: Mapped[date] = mapped_column(Date, nullable=False)
    situacao: Mapped[str] = mapped_column(String(20), nullable=False, default="aberta", server_default="aberta")
    pago_em: Mapped[date] = mapped_column(Date, nullable=True)
    observacao: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class PortalRecado(Base):
    __tablename__ = "portal_recados"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"], name="fk_recado_residente", ondelete="RESTRICT"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False, index=True)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    texto: Mapped[str] = mapped_column(Text, nullable=False)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    autor_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class AlergiaResidente(Base):
    """042 (#344): alergia estruturada do residente; fonte oficial (o texto `residentes.alergias` e legado).

    Sem edicao: corrigir = inativar com motivo e registrar de novo. ``nenhuma_conhecida``
    e o estado explicito "nega alergias conhecidas" (sem substancia).
    """
    __tablename__ = "alergias_residente"
    __table_args__ = (
        ForeignKeyConstraint(["residente_id", "ilpi_id"], ["residentes.id", "residentes.instituicao_id"],
                             name="fk_alergias_residente_ilpi", ondelete="RESTRICT"),
        CheckConstraint(
            "(tipo = 'nenhuma_conhecida' AND substancia IS NULL AND gravidade IS NULL AND reacao IS NULL) OR "
            "(tipo IN ('medicamento','alimento','outro') AND substancia IS NOT NULL AND length(trim(substancia)) > 0 "
            "AND gravidade IN ('leve','moderada','grave','desconhecida'))",
            name="ck_alergias_conteudo"),
        CheckConstraint(
            "(inativada_em IS NULL AND inativada_por IS NULL AND motivo_inativacao IS NULL) OR "
            "(inativada_em IS NOT NULL AND inativada_por IS NOT NULL AND motivo_inativacao IS NOT NULL "
            "AND length(trim(motivo_inativacao)) > 0)",
            name="ck_alergias_inativacao"),
        Index("ix_alergias_ilpi_residente", "ilpi_id", "residente_id"),
        Index("uq_alergias_nenhuma_ativa", "residente_id", unique=True,
              sqlite_where=sa.text("tipo = 'nenhuma_conhecida' AND inativada_em IS NULL"),
              postgresql_where=sa.text("tipo = 'nenhuma_conhecida' AND inativada_em IS NULL")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), nullable=False)
    substancia: Mapped[str] = mapped_column(String(255), nullable=True)
    gravidade: Mapped[str] = mapped_column(String(20), nullable=True)
    reacao: Mapped[str] = mapped_column(Text, nullable=True)
    autor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)
    inativada_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=True)
    inativada_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    motivo_inativacao: Mapped[str] = mapped_column(Text, nullable=True)


class PortalFamiliaConfig(Base):
    # 037 (#303): o que o portal mostra, por ILPI. Sem linha = desligado e tudo bloqueado.
    __tablename__ = "portal_familia_config"
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), primary_key=True)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    categorias: Mapped[list] = mapped_column(sa.JSON, nullable=False, default=list)
    atualizado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), server_default=func.now(), nullable=False)


class PrescricaoAlerta(Base):
    """043 (#345): alerta de alergia/duplicidade confirmado na ativacao da prescricao.

    Append-only (gatilhos na 043). O texto e o retrato do que a pessoa viu; a
    justificativa e quem confirmou vem da sessao. Uma linha por alerta.
    """
    __tablename__ = "prescricao_alertas"
    __table_args__ = (
        ForeignKeyConstraint(["prescricao_id", "ilpi_id", "residente_id"],
                             ["prescricoes.id", "prescricoes.ilpi_id", "prescricoes.residente_id"],
                             name="fk_prescricao_alertas_prescricao", ondelete="RESTRICT"),
        CheckConstraint("tipo IN ('alergia','duplicidade','alergia_texto_livre')", name="ck_prescricao_alertas_tipo"),
        CheckConstraint("length(trim(justificativa)) > 0", name="ck_prescricao_alertas_justificativa"),
        UniqueConstraint("prescricao_id", "chave", name="uq_prescricao_alertas_chave"),
        Index("ix_prescricao_alertas_ilpi_prescricao", "ilpi_id", "prescricao_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=gen_uuid)
    ilpi_id: Mapped[str] = mapped_column(String(36), ForeignKey("instituicoes.id", ondelete="RESTRICT"), nullable=False)
    residente_id: Mapped[str] = mapped_column(String(36), nullable=False)
    prescricao_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), nullable=False)
    chave: Mapped[str] = mapped_column(String(120), nullable=False)
    referencia_id: Mapped[str] = mapped_column(String(36), nullable=True)
    texto: Mapped[str] = mapped_column(Text, nullable=False)
    justificativa: Mapped[str] = mapped_column(Text, nullable=False)
    confirmado_por: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    confirmado_em: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
