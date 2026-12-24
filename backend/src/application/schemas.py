from pydantic import BaseModel, EmailStr, Field, computed_field, field_validator, model_validator
from typing import Any, Literal, Optional, Union
from datetime import date, datetime
import re
from decimal import Decimal, InvalidOperation
from typing import Annotated
from unicodedata import normalize
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import AwareDatetime, BeforeValidator, ConfigDict
from ..domain.validators import validate_cpf, validate_cnpj, validate_cns, validate_password
from pydantic_core import PydanticCustomError
from .cuidado_detalhes import TIPOS_CUIDADO


def _senha_valida(v: str) -> str:
    """Politica de senha (#333). PydanticCustomError, e nao ValueError: com
    ValueError o Pydantic prefixa "Value error, " e o prefixo chegava a tela."""
    ok, msg = validate_password(v)
    if not ok:
        raise PydanticCustomError("senha_invalida", msg)
    return v

# ---- User / Auth ----
class UserRegister(BaseModel):
    nome: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(..., min_length=8)

    @field_validator("password")
    @classmethod
    def pwd_strength(cls, v):
        return _senha_valida(v)

    @field_validator("email")
    @classmethod
    def lower_email(cls, v):
        return v.lower().strip()

class UserLogin(BaseModel):
    email: EmailStr
    password: str
    scope: Optional[str] = None
    ilpi_id: Optional[str] = None
    perfil_id: Optional[str] = None

    @field_validator("email")
    @classmethod
    def lower_email(cls, v):
        return v.lower().strip()

class UserResponse(BaseModel):
    id: str
    nome: str
    email: str
    ativo: bool = True
    is_superuser: bool = False
    exige_troca_senha: bool = False
    class Config:
        from_attributes = True

class PerfilResumo(BaseModel):
    id: str
    nome: str


class UsuarioLocalResponse(UserResponse):
    """#385 (E2.6): na ficha, o perfil de acesso ativo da pessoa nesta ILPI."""
    perfis: list[PerfilResumo] = []


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    exige_troca_senha: bool = False

class ContextSelection(BaseModel):
    scope: str
    ilpi_id: Optional[str] = None
    perfil_id: Optional[str] = None

class PermissoesSessaoResponse(BaseModel):
    scope: str
    ilpi_id: Optional[str] = None
    ilpi_nome: Optional[str] = None
    perfil_nome: Optional[str] = None
    permissoes: list[str]

# UX-02 (#85): resumo do Dashboard. Bloco `None` = sem permissao de leitura do
# modulo (nao exibir); zero e resultado real da contagem.
class DashboardOcupacao(BaseModel):
    leitos_ativos: int
    ocupados: int
    livres: int
    indisponiveis: int

class DashboardAusencias(BaseModel):
    total: int
    hospitalizacoes: int

class DashboardPlanos(BaseModel):
    vigentes: int
    em_revisao: int
    em_elaboracao: int
    aprovados_aguardando_vigencia: int

class DashboardEquipe(BaseModel):
    ativos: int
    afastados: int

class DashboardSemanaIntercorrencias(BaseModel):
    inicio: date
    total: int

class DashboardIntercorrenciasSemanaisResponse(BaseModel):
    fuso: str
    semanas: list[DashboardSemanaIntercorrencias]

class DashboardResumoResponse(BaseModel):
    gerado_em: datetime
    residentes_total: Optional[int] = None
    ocupacao: Optional[DashboardOcupacao] = None
    ausencias_ativas: Optional[DashboardAusencias] = None
    intercorrencias_abertas: Optional[int] = None
    admissoes_em_andamento: Optional[int] = None
    planos: Optional[DashboardPlanos] = None
    equipe: Optional[DashboardEquipe] = None

# ---- Central de alertas (#107, #117): projecao, nunca persistida ----
AlertaGravidade = Literal["critico", "atencao", "aviso"]
AlertaCategoria = Literal["admissao_documentos", "avaliacao_grau_pais", "plantao", "ocupacao_equipe"]
# Dominio documentado (ROADMAP §16); nesta fase so "alerta" e "pendencia" sao emitidos.
AlertaNatureza = Literal["alerta", "pendencia", "informativo", "atividade"]


class AlertaEstadoItem(BaseModel):
    """#123: o que a equipe fez sobre o alerta (estado aberto do episodio atual)."""

    id: str
    situacao: Literal["assumido", "em_atendimento"]
    por_nome: str
    por_mim: bool
    assumido_em: datetime
    em_atendimento_em: Optional[datetime] = None


class AlertaAcao(BaseModel):
    alerta_id: str = Field(..., min_length=3, max_length=255)


class AlertaEstadoResposta(BaseModel):
    alerta_id: str
    estado: Optional[AlertaEstadoItem] = None


class AlertaEstadoHistorico(BaseModel):
    id: str
    situacao: Literal["assumido", "em_atendimento", "resolvido", "liberado", "expirado", "encerrado"]
    por_nome: str
    assumido_em: datetime
    em_atendimento_em: Optional[datetime] = None
    encerrado_em: Optional[datetime] = None
    encerramento: Optional[Literal["fonte", "liberado", "janela", "saida"]] = None


class AlertaExpiradoItem(BaseModel):
    """G5 (#198): episodio que expirou sem registro no periodo — leitura para o Meu Plantao."""

    id: str
    alerta_id: str
    regra: str
    residente_id: Optional[str] = None
    por_nome: str
    assumido_em: datetime
    encerrado_em: datetime


class AlertaGestorItem(BaseModel):
    # id estavel: regra:referencia[:contexto] — nunca muda so porque a projecao foi recalculada.
    id: str
    regra: str
    categoria: AlertaCategoria
    gravidade: AlertaGravidade
    natureza: AlertaNatureza
    titulo: str
    detalhe: Optional[str] = None
    residente_id: Optional[str] = None
    residente_nome: Optional[str] = None
    referencia_id: Optional[str] = None
    # Localizacao operacional minima do residente (nao exige quartos_leitos:ler).
    unidade: Optional[str] = None
    quarto: Optional[str] = None
    leito: Optional[str] = None
    local: Optional[str] = None
    # desde: quando nasceu a situacao de origem; prazo: quando vence/venceu (so se o dominio fornece).
    desde: Optional[datetime] = None
    prazo: Optional[datetime] = None
    # #123: estado persistente (nulo = novo, ninguem assumiu).
    estado: Optional[AlertaEstadoItem] = None


class AlertaGestorContagem(BaseModel):
    critico: int = 0
    atencao: int = 0
    aviso: int = 0
    alerta: int = 0
    pendencia: int = 0
    informativo: int = 0
    atividade: int = 0
    total: int = 0


class AlertaGestorResponse(BaseModel):
    gerado_em: datetime
    # Fuso da ILPI em que os prazos por data foram calculados (apresentacao de "vence hoje").
    fuso: str = "America/Sao_Paulo"
    contagem: AlertaGestorContagem
    alertas: list[AlertaGestorItem]

class PrimeiroAcessoUpdate(BaseModel):
    nova_senha: str = Field(..., min_length=8)
    confirmar: str = Field(..., min_length=8)

    @field_validator("nova_senha")
    @classmethod
    def pwd_strength(cls, v):
        return _senha_valida(v)

class PasswordUpdate(BaseModel):
    # SAFE2-B/H01: a senha atual é prova de posse, não candidata. A política de
    # força NÃO se aplica a ela: exigir 8+ aqui travaria conta cuja senha foi
    # criada antes da política — e o que importa é conferir com o hash gravado.
    senha_atual: str = Field(..., min_length=1)
    nova_senha: str = Field(..., min_length=8)
    confirmar_senha: str = Field(..., min_length=8)

    @field_validator("nova_senha")
    @classmethod
    def pwd_strength(cls, v):
        return _senha_valida(v)

# ---- Instituicao ----
class InstituicaoCreate(BaseModel):
    razao_social: str = Field(..., min_length=2)
    nome_fantasia: Optional[str] = None
    finalidade: Optional[str] = None
    cnpj: Optional[str] = None
    endereco: Optional[str] = None
    municipio: Optional[str] = None
    uf: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[EmailStr] = None
    responsavel_legal: Optional[str] = None
    responsavel_tecnico: Optional[str] = None
    capacidade: Optional[int] = Field(None, ge=0)
    licenca_sanitaria: Optional[str] = None
    validade_licenca: Optional[date] = None
    fuso_horario: Optional[str] = "America/Sao_Paulo"
    situacao: Optional[str] = "ativa"

    @field_validator("cnpj")
    @classmethod
    def validate_cnpj_field(cls, v):
        if v is None or v.strip()=="":
            return v
        if not validate_cnpj(v):
            raise ValueError("CNPJ inválido")
        return re.sub(r"\D","",v)

    @field_validator("uf")
    @classmethod
    def validate_uf_field(cls, v):
        if v is None or v.strip() == "":
            return None
        value = v.strip().upper()
        if value not in UF_VALIDAS:
            raise ValueError("UF inválida")
        return value

class InstituicaoUpdate(BaseModel):
    razao_social: Optional[str] = None
    nome_fantasia: Optional[str] = None
    finalidade: Optional[str] = None
    cnpj: Optional[str] = None
    endereco: Optional[str] = None
    municipio: Optional[str] = None
    uf: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[EmailStr] = None
    responsavel_legal: Optional[str] = None
    responsavel_tecnico: Optional[str] = None
    capacidade: Optional[int] = None
    licenca_sanitaria: Optional[str] = None
    validade_licenca: Optional[date] = None
    fuso_horario: Optional[str] = None
    situacao: Optional[str] = None

    @field_validator("cnpj")
    @classmethod
    def validate_cnpj_field(cls, v):
        if v is None or v.strip() == "":
            return v
        if not validate_cnpj(v):
            raise ValueError("CNPJ inválido")
        return re.sub(r"\D", "", v)

    @field_validator("uf")
    @classmethod
    def validate_uf_field(cls, v):
        if v is None or v.strip() == "":
            return None
        value = v.strip().upper()
        if value not in UF_VALIDAS:
            raise ValueError("UF inválida")
        return value

class InstituicaoResponse(InstituicaoCreate):
    id: str
    created_at: Optional[datetime] = None
    class Config:
        from_attributes = True

class OnboardingStart(BaseModel):
    usar_usuario_atual_como_admin: bool

class UsuarioAdminCreate(BaseModel):
    nome: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    perfil_id: Optional[str] = None

    @field_validator("email")
    @classmethod
    def lower_email(cls, v):
        return v.lower().strip()

class UsuarioAdminResponse(UserResponse):
    senha_temporaria: str

class UsuarioAdminUpdate(BaseModel):
    nome: Optional[str] = Field(None, min_length=2, max_length=255)

class FuncionarioAdminCreate(BaseModel):
    nome: str = Field(..., min_length=2, max_length=255)
    cpf: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[EmailStr] = None
    cargo: Optional[str] = None
    profissao: Optional[str] = None
    conselho_profissional: Optional[str] = None
    numero_conselho: Optional[str] = None
    uf_conselho: Optional[str] = None
    criar_usuario: bool = False
    perfil_id: Optional[str] = None

    @field_validator("cpf")
    @classmethod
    def cpf_valid(cls, v):
        if v is None or v.strip() == "":
            return None
        if not validate_cpf(v):
            raise ValueError("CPF inválido")
        return re.sub(r"\D", "", v)

    @field_validator("uf_conselho")
    @classmethod
    def uf_conselho_valid(cls, v):
        if v is None or v.strip() == "":
            return None
        value = v.strip().upper()
        if value not in UF_VALIDAS:
            raise ValueError("UF do conselho inválida")
        return value

class FuncionarioUpdate(BaseModel):
    nome: Optional[str] = Field(None, min_length=2, max_length=255)
    cpf: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[EmailStr] = None
    cargo: Optional[str] = None
    profissao: Optional[str] = None
    conselho_profissional: Optional[str] = None
    numero_conselho: Optional[str] = None
    uf_conselho: Optional[str] = None

    @field_validator("cpf")
    @classmethod
    def cpf_valid(cls, v):
        if v is None or v.strip() == "":
            return None
        if not validate_cpf(v):
            raise ValueError("CPF inválido")
        return re.sub(r"\D", "", v)

    @field_validator("uf_conselho")
    @classmethod
    def uf_conselho_valid(cls, v):
        if v is None or v.strip() == "":
            return None
        value = v.strip().upper()
        if value not in UF_VALIDAS:
            raise ValueError("UF do conselho inválida")
        return value

class FuncionarioResponse(BaseModel):
    id: str
    ilpi_id: str
    usuario_id: Optional[str] = None
    nome: str
    cpf: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[str] = None
    cargo: Optional[str] = None
    profissao: Optional[str] = None
    conselho_profissional: Optional[str] = None
    numero_conselho: Optional[str] = None
    uf_conselho: Optional[str] = None
    situacao: str = "ativo"
    senha_temporaria: Optional[str] = None
    class Config:
        from_attributes = True

class VincularUsuarioFuncionario(BaseModel):
    usuario_id: str

class UsuarioPerfilAssign(BaseModel):
    perfil_id: str

class PerfilAdminCreate(BaseModel):
    nome: str = Field(..., min_length=2, max_length=100)
    chave: str = Field(..., min_length=2, max_length=100)
    descricao: Optional[str] = None

class PerfilResponse(PerfilAdminCreate):
    id: str
    ilpi_id: Optional[str] = None
    escopo: str
    situacao: str
    class Config:
        from_attributes = True

class PerfilPermissoesUpdate(BaseModel):
    permissoes: list[str]


class PermissaoDoPerfil(BaseModel):
    chave: str
    modulo: str
    acao: str
    descricao: Optional[str] = None
    # False = fora do catálogo local (módulo clínico, só-global ou curinga):
    # o PUT local não aceita a chave e, por substituir a lista, a apagaria.
    editavel: bool
    # E2.0 (#379): a matriz proibe a chave a este perfil; na sessao ela nao vale.
    vedada: bool = False


class PerfilPermissoesResponse(BaseModel):
    perfil_id: str
    permissoes: list[PermissaoDoPerfil]
    # Só é seguro editar pelo PUT local quando todas as permissões são editáveis.
    editavel: bool
    # #367: perfil padrão (clone de template) e perfil do sistema (Gestor/Administrador, não editável).
    perfil_padrao: bool = False
    perfil_sistema: bool = False

class ResetPasswordResponse(BaseModel):
    senha_temporaria: str


class PlatformPrimeiroGestorCreate(BaseModel):
    """PLATFORM-1A: primeiro gestor de uma ILPI, criado pelo operador da plataforma.

    Nao aceita `perfil_id`: o perfil e sempre o clone institucional de
    `ilpi_admin` da propria ILPI. Deixar o chamador escolher abriria caminho para
    apontar um perfil de outro tenant.
    """

    nome: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    cpf: Optional[str] = None
    telefone: Optional[str] = None
    cargo: Optional[str] = Field(None, max_length=100)

    @field_validator("email")
    @classmethod
    def lower_email(cls, v):
        return v.lower().strip()

    @field_validator("cpf")
    @classmethod
    def cpf_valid(cls, v):
        if v is None or v.strip() == "":
            return None
        if not validate_cpf(v):
            raise ValueError("CPF inválido")
        return re.sub(r"\D", "", v)


UF_VALIDAS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
    "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
    "SP", "SE", "TO",
}

# ---- Residente ----
class D3Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AdmissaoCreate(D3Input):
    residente_id: str = Field(min_length=1, max_length=36)
    responsavel_funcionario_id: Optional[str] = Field(None, min_length=1, max_length=36)


class AdmissaoAcao(D3Input):
    lock_version: int = Field(ge=0, strict=True)


class AdmissaoAvancar(AdmissaoAcao):
    etapa_destino: Literal["triagem", "documentacao", "avaliacoes", "contrato", "quarto_leito", "pais", "concluida"]


class AdmissaoMotivo(AdmissaoAcao):
    motivo: str = Field(min_length=1, max_length=2000)


class AdmissaoResponsavel(AdmissaoMotivo):
    responsavel_funcionario_id: Optional[str] = Field(..., min_length=1, max_length=36)


class AdmissaoContrato(AdmissaoMotivo):
    documento_id: Optional[str] = Field(None, min_length=1, max_length=36)


class AdmissaoRequisitoAvaliacao(D3Input):
    # Requisito do processo, nao respostas nem decisao clinica.
    tipo: str = Field(min_length=1, max_length=50)
    instrumento: Optional[str] = Field(None, min_length=1, max_length=100)
    origem: str = Field(min_length=1, max_length=255)


class AdmissaoRequisitos(AdmissaoMotivo):
    avaliacoes_requeridas: list[AdmissaoRequisitoAvaliacao] = Field(max_length=50)


class AdmissaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    situacao: str
    autor_id: str
    responsavel_funcionario_id: Optional[str]
    iniciada_em: datetime
    concluida_em: Optional[datetime]
    cancelada_em: Optional[datetime]
    desistencia_em: Optional[datetime]
    motivo_cancelamento: Optional[str]
    motivo_desistencia: Optional[str]
    contrato_registrado_em: Optional[datetime]
    contrato_documento_id: Optional[str]
    avaliacoes_requeridas: list[AdmissaoRequisitoAvaliacao]
    lock_version: int
    created_at: datetime
    updated_at: datetime


# Pós-QA E4.1/E4.4 (054): estado civil em escolha única; demais campos civis em texto curto.
ESTADOS_CIVIS = ("solteiro", "casado", "uniao_estavel", "separado", "divorciado", "viuvo", "nao_informado")
EstadoCivil = Literal["solteiro", "casado", "uniao_estavel", "separado", "divorciado", "viuvo", "nao_informado"]
# E4.1: a foto chega como imagem embutida (data URL), já reduzida pela tela.
FOTO_MAX_CARACTERES = 400_000
_FOTO_DATA_URL = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


def _validar_foto(v):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if len(v) > FOTO_MAX_CARACTERES:
        raise ValueError("A foto é grande demais. Use uma imagem menor.")
    if not _FOTO_DATA_URL.match(v):
        raise ValueError("A foto deve ser uma imagem JPG, PNG ou WebP.")
    return v


class ResidenteCreate(BaseModel):
    instituicao_id: Optional[str] = None
    nome: str = Field(..., min_length=2)
    nome_social: Optional[str] = None
    cpf: Optional[str] = None
    rg: Optional[str] = None
    cns: Optional[str] = None
    data_nascimento: date
    sexo: Optional[str] = None
    foto: Optional[str] = None
    # M14 (#172): situacao e data_admissao fora do contrato de escrita. O servidor
    # cria sempre "Em admissao"; so a Admissao ativa e so a saida (N2) tira de
    # "Ativo". Extras enviados sao ignorados.
    # F5A-3A2: grau_dependencia REMOVIDO do contrato de escrita. O campo
    # legado em Residente é congelado (sem escrita, sem sincronização);
    # a fonte oficial é GrauDependencia. Extras enviados são ignorados.
    # #344 (D6): alergias REMOVIDO do contrato de escrita. O texto legado é
    # congelado; a fonte oficial é AlergiaResidente (/alergias). Extras ignorados.
    restricoes: Optional[str] = None
    necessidades_especiais: Optional[str] = None
    observacoes: Optional[str] = None
    # 054 (E4.1): dieta à parte das alergias; (E4.4) identificação civil.
    restricao_alimentar: Optional[str] = Field(None, max_length=2000)
    apelido: Optional[str] = Field(None, max_length=100)
    estado_civil: Optional[EstadoCivil] = None
    naturalidade: Optional[str] = Field(None, max_length=120)
    profissao: Optional[str] = Field(None, max_length=120)
    cidade_origem: Optional[str] = Field(None, max_length=120)

    @field_validator("foto")
    @classmethod
    def foto_valida(cls, v):
        return _validar_foto(v)

    @field_validator("cpf")
    @classmethod
    def cpf_valid(cls, v):
        if v is None or v.strip()=="":
            return v
        if not validate_cpf(v):
            raise ValueError("CPF inválido")
        return re.sub(r"\D","",v)

    @field_validator("cns")
    @classmethod
    def cns_valid(cls, v):
        if v is None or v.strip()=="":
            return v
        if not validate_cns(v):
            raise ValueError("CNS inválido")
        return re.sub(r"\D","",v)

    @field_validator("data_nascimento")
    @classmethod
    def birth_not_future(cls, v):
        if v and v > date.today():
            raise ValueError("Data de nascimento não pode ser futura")
        return v

class ResidenteUpdate(BaseModel):
    nome: Optional[str] = None
    nome_social: Optional[str] = None
    cpf: Optional[str] = None
    rg: Optional[str] = None
    cns: Optional[str] = None
    data_nascimento: Optional[date] = None
    sexo: Optional[str] = None
    foto: Optional[str] = None
    # M14 (#172): sem situacao e data_admissao no update (Admissao e saida decidem).
    # F5A-3A2: sem grau_dependencia no update (legado congelado).
    # #344 (D6): sem alergias no update (legado congelado).
    restricoes: Optional[str] = None
    necessidades_especiais: Optional[str] = None
    observacoes: Optional[str] = None
    restricao_alimentar: Optional[str] = Field(None, max_length=2000)
    apelido: Optional[str] = Field(None, max_length=100)
    estado_civil: Optional[EstadoCivil] = None
    naturalidade: Optional[str] = Field(None, max_length=120)
    profissao: Optional[str] = Field(None, max_length=120)
    cidade_origem: Optional[str] = Field(None, max_length=120)

    @field_validator("foto")
    @classmethod
    def foto_valida(cls, v):
        return _validar_foto(v)

class ResidenteResponse(ResidenteCreate):
    id: str

    # E4.1: a regra da foto vale na escrita; a leitura devolve o que já está gravado.
    @field_validator("foto")
    @classmethod
    def foto_valida(cls, v):
        return v
    # M14 (#172): continuam na leitura, fora da escrita.
    data_admissao: Optional[date] = None
    situacao: Optional[str] = None
    # F5A-3A2: leitura do legado mantida por compatibilidade; escrita
    # bloqueada (ausente em Create/Update). Fonte oficial: GrauDependencia.
    grau_dependencia: Optional[str] = None
    # #344 (D6): texto legado de alergias, so leitura. Fonte oficial: /alergias.
    alergias: Optional[str] = None
    created_at: Optional[datetime] = None
    class Config:
        from_attributes = True

# ---- Familiar ----
class FamiliarCreate(BaseModel):
    residente_id: str
    nome: str
    cpf: Optional[str] = None
    parentesco: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[str] = None
    endereco: Optional[str] = None
    tipo_responsabilidade: Optional[str] = None
    autorizacao_acesso: Optional[bool] = False

class FamiliarUpdate(BaseModel):
    # F5A-2B: update nunca controla tenant (ilpi_id/instituicao_id ausentes
    # por construção) e nunca transfere vínculo (residente_id imutável por
    # decisão oficial; eventual troca exige fluxo próprio, auditável).
    nome: Optional[str] = None
    cpf: Optional[str] = None
    parentesco: Optional[str] = None
    telefone: Optional[str] = None
    email: Optional[str] = None
    endereco: Optional[str] = None
    tipo_responsabilidade: Optional[str] = None
    autorizacao_acesso: Optional[bool] = None

class FamiliarResponse(FamiliarCreate):
    id: str
    # 036 (#271): so a rota /familiares/{id}/portal muda este valor.
    portal_ativo: bool = False
    class Config:
        from_attributes = True

# ---- Medicamento ----
class MedicamentoCreate(BaseModel):
    nome: str
    principio_ativo: Optional[str] = None
    apresentacao: Optional[str] = None
    concentracao: Optional[str] = None
    unidade: Optional[str] = None
    lote: Optional[str] = None
    validade: Optional[date] = None
    fabricante: Optional[str] = None
    situacao: Optional[str] = "ativo"

class MedicamentoResponse(MedicamentoCreate):
    id: str
    class Config:
        from_attributes = True

class MedicamentoUpdate(BaseModel):
    nome: Optional[str] = None
    principio_ativo: Optional[str] = None
    apresentacao: Optional[str] = None
    concentracao: Optional[str] = None
    unidade: Optional[str] = None
    lote: Optional[str] = None
    validade: Optional[date] = None
    fabricante: Optional[str] = None
    situacao: Optional[str] = None

# ---- Prescricao ----
class PrescricaoCreate(BaseModel):
    residente_id: str
    medicamento_id: str
    prescritor: str
    dose: str
    via: Optional[str] = None
    frequencia: Optional[str] = None
    horarios: Optional[str] = None
    inicio: date
    termino: Optional[date] = None
    orientacoes: Optional[str] = None
    situacao: Optional[str] = "ativa"

class PrescricaoResponse(PrescricaoCreate):
    id: str
    class Config:
        from_attributes = True

# ---- C5: independent contracts; legacy schemas above remain unchanged ----
C5Text = Annotated[str, Field(min_length=1, max_length=255)]
C5ShortText = Annotated[str, Field(min_length=1, max_length=50)]


class C5Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class C5MedicamentoCreate(C5Input):
    nome: C5Text
    principio_ativo: Optional[C5Text] = None
    apresentacao: Optional[Annotated[str, Field(min_length=1, max_length=100)]] = None
    concentracao: Optional[Annotated[str, Field(min_length=1, max_length=100)]] = None
    unidade: Optional[C5ShortText] = None
    fabricante: Optional[C5Text] = None
    situacao: Literal["ativo", "inativo"] = "ativo"


class C5MedicamentoPatch(C5Input):
    nome: Optional[C5Text] = None
    principio_ativo: Optional[C5Text] = None
    apresentacao: Optional[Annotated[str, Field(min_length=1, max_length=100)]] = None
    concentracao: Optional[Annotated[str, Field(min_length=1, max_length=100)]] = None
    unidade: Optional[C5ShortText] = None
    fabricante: Optional[C5Text] = None
    situacao: Optional[Literal["ativo", "inativo"]] = None

    @model_validator(mode="after")
    def required_when_present(self):
        for key in ("nome", "situacao"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError("Nome e situação não podem ficar vazios")
        return self


class C5PrescricaoCreate(C5Input):
    residente_id: C5ShortText
    medicamento_id: C5ShortText
    # E2.1 (#381): o prescritor e o medico logado (cadastro dele). Estes campos sao
    # aceitos por compatibilidade e ignorados.
    prescritor_nome: Optional[C5Text] = None
    prescritor_categoria: Optional[C5ShortText] = None
    prescritor_conselho: Optional[C5ShortText] = None
    prescritor_numero: Optional[C5ShortText] = None
    prescritor_uf: Optional[Annotated[str, Field(min_length=2, max_length=2)]] = None
    dose: C5ShortText
    unidade: C5ShortText
    via: C5ShortText
    frequencia: Optional[C5ShortText] = None
    inicio: date
    termino: Optional[date] = None
    orientacoes: Optional[str] = None
    # 062 (#434): "a cada X horas" (D9: so divisores de 24) e "se necessario" (D11).
    # Nos dois a frequencia e escrita pelo servidor.
    tipo_posologia: Literal["horarios_fixos", "intervalo", "se_necessario"] = "horarios_fixos"
    intervalo_horas: Optional[Literal[1, 2, 3, 4, 6, 8, 12, 24]] = None
    sos_indicacao: Optional[Annotated[str, Field(min_length=1, max_length=500)]] = None
    sos_intervalo_minimo_min: Optional[Annotated[int, Field(ge=1, le=1440)]] = None
    sos_max_doses_24h: Optional[Annotated[int, Field(ge=1, le=48)]] = None

    @field_validator("dose")
    @classmethod
    def positive_dose(cls, value):
        try:
            number = Decimal(value)
        except InvalidOperation:
            raise ValueError("A dose deve ser um número maior que zero (ex.: 1 ou 0,5)")
        if not number.is_finite() or number <= 0:
            raise ValueError("A dose deve ser um número maior que zero (ex.: 1 ou 0,5)")
        return value

    @model_validator(mode="after")
    def posologia(self):
        tipo = self.tipo_posologia
        if tipo == "horarios_fixos" and self.frequencia:
            # SOS ou intervalo escrito na frequencia seria lido como horario fixo.
            text = normalize("NFKD", self.frequencia).encode("ascii", "ignore").decode().lower()
            if re.search(r"\b(prn|sos)\b|se\s+necessari|\d\s*/\s*\d|\b(?:a\s+)?cada\s+\d|\b\d+\s*(?:h|horas?)\b", text):
                raise ValueError("Para \"se necessário\" (SOS) ou \"a cada X horas\", escolha o tipo de posologia em vez de escrever na frequência")
        if tipo != "horarios_fixos" and self.frequencia:
            raise ValueError("Em \"a cada X horas\" e \"se necessário\" a frequência é preenchida pelo sistema: deixe-a em branco")
        if (tipo == "intervalo") != (self.intervalo_horas is not None):
            raise ValueError("Informe de quantas em quantas horas só na posologia \"a cada X horas\"")
        sos = (self.sos_indicacao, self.sos_intervalo_minimo_min, self.sos_max_doses_24h)
        if tipo == "se_necessario" and not all(sos):
            raise ValueError("No \"se necessário\", informe a indicação, o intervalo mínimo entre doses e o máximo de doses em 24 horas")
        if tipo != "se_necessario" and any(v is not None for v in sos):
            raise ValueError("Indicação, intervalo mínimo e máximo em 24 horas só valem no \"se necessário\"")
        return self

    @model_validator(mode="after")
    def clinical_fields(self):
        council = (self.prescritor_conselho, self.prescritor_numero, self.prescritor_uf)
        if any(council) and not all(council):
            raise ValueError("Informe conselho, número e UF do prescritor juntos")
        if self.termino is not None and self.termino < self.inicio:
            raise ValueError("O término não pode ser antes do início")
        if self.termino == date.max:
            raise ValueError("Data de término fora do intervalo aceito")
        return self


class C5Ativacao(C5Input):
    # 062 (#434): horarios fixos pedem `horarios`; "a cada X horas" pede so o
    # `primeiro_horario` (o servidor gera os outros); "se necessario" nao pede
    # nenhum. A regra por tipo fica na ativacao, que conhece a prescricao.
    horarios: list[Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]] = Field(default_factory=list, max_length=1440)
    primeiro_horario: Optional[Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]] = None
    # E1.1 (#371): ignorado; o horario e interpretado no fuso da ILPI. Mantido por compatibilidade.
    timezone: Optional[Annotated[str, Field(min_length=1, max_length=100)]] = None
    vigencia_inicio: AwareDatetime
    vigencia_fim: Optional[AwareDatetime] = None
    # 043 (#345): chaves dos alertas de alergia/duplicidade que a pessoa viu e
    # confirma, com uma justificativa. Precisam cobrir exatamente os alertas atuais.
    confirmacoes: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list, max_length=200)
    justificativa_alerta: Optional[Annotated[str, Field(min_length=1, max_length=2000)]] = None

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Fuso horário inválido")
        return value

    @model_validator(mode="after")
    def valid_schedule(self):
        if len(set(self.horarios)) != len(self.horarios):
            raise ValueError("Há horários repetidos. Informe cada horário uma vez só")
        if self.horarios and self.primeiro_horario is not None:
            raise ValueError("Informe os horários ou só o primeiro horário, não os dois")
        if self.vigencia_fim is not None and self.vigencia_fim <= self.vigencia_inicio:
            raise ValueError("O fim deve ser depois do início")
        if len(set(self.confirmacoes)) != len(self.confirmacoes):
            raise ValueError("O mesmo alerta foi confirmado mais de uma vez")
        if bool(self.confirmacoes) != bool(self.justificativa_alerta):
            raise ValueError("Para confirmar o alerta, escreva a justificativa (a justificativa só vale ao confirmar um alerta)")
        return self


class C5Motivo(C5Input):
    motivo: Annotated[str, Field(min_length=1)]


class C5Substituicao(C5Motivo):
    prescricao: C5PrescricaoCreate
    programacao: C5Ativacao


class C5Resultado(C5Input):
    resultado: Literal["administrada", "recusada", "omitida"]
    ocorrido_em: AwareDatetime
    quantidade_realizada: Optional[Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]] = None
    justificativa: Optional[Annotated[str, Field(min_length=1)]] = None
    observacao: Optional[str] = None

    @model_validator(mode="after")
    def outcome_fields(self):
        if self.resultado == "administrada" and self.quantidade_realizada is None:
            raise ValueError("Informe a quantidade administrada")
        if self.resultado != "administrada" and not self.justificativa:
            raise ValueError("Informe o motivo da recusa ou de não ter sido feito")
        return self


class C5AdministracaoCreate(C5Resultado):
    dose_prevista_id: C5ShortText
    # E1.3 (#372): justificativa quando a API aponta divergencia (quantidade, janela).
    justificativa_divergencia: Optional[Annotated[str, Field(min_length=1, max_length=2000)]] = None


class C5AdministracaoSobDemandaCreate(C5Resultado):
    """#435 (Fase B, M2): dose do SOS, criada junto da administracao.

    D13: so `administrada` ou `recusada` (`omitida` nao se aplica a quem nao tem
    horario). `motivo`: por que foi preciso agora; fica na dose sob demanda.
    """
    prescricao_id: C5ShortText
    resultado: Literal["administrada", "recusada"]
    motivo: Annotated[str, Field(min_length=1, max_length=500)]
    justificativa_divergencia: Optional[Annotated[str, Field(min_length=1, max_length=2000)]] = None


class C5Estorno(C5Motivo):
    substituto: Optional[C5Resultado] = None


class C5MedicamentoResponse(C5MedicamentoCreate):
    model_config = ConfigDict(from_attributes=True, extra="ignore")
    id: str
    ilpi_id: str
    autor_id: Optional[str] = None
    created_at: datetime


class C5ProgramacaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    prescricao_id: str
    horarios: list[str]
    timezone: str
    vigencia_inicio: datetime
    vigencia_fim: Optional[datetime]
    cobertura_ate: Optional[datetime]
    situacao: str
    autor_id: str
    created_at: datetime


class C5AlertaPrescricao(BaseModel):
    """043 (#345): alerta calculado na hora; so os que exigem confirmacao bloqueiam a ativacao."""
    tipo: Literal["alergia", "duplicidade", "alergia_texto_livre"]
    chave: str
    referencia_id: Optional[str] = None
    texto: str
    requer_confirmacao: bool


class C5AlertaConfirmado(BaseModel):
    texto: str
    justificativa: Optional[str] = None
    confirmado_em: Optional[datetime] = None
    confirmado_por_nome: Optional[str] = None


class C5SosResumo(BaseModel):
    """#435: calculado na leitura, sobre os registros vigentes da prescricao e das
    versoes que ela substituiu. Informa; quem decide dar e o profissional (D11)."""
    ultimo_registro_em: Optional[datetime] = None
    ultimo_resultado: Optional[str] = None
    ultima_administrada_em: Optional[datetime] = None
    # ultima administrada + intervalo minimo; None sem dose dada.
    pode_a_partir_de: Optional[datetime] = None
    administradas_24h: int = 0


class C5PrescricaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    medicamento_id: str
    autor_id: Optional[str]
    prescritor: str
    prescritor_nome: Optional[str]
    prescritor_categoria: Optional[str]
    prescritor_conselho: Optional[str]
    prescritor_numero: Optional[str]
    prescritor_uf: Optional[str]
    dose: str
    unidade: Optional[str]
    via: Optional[str]
    frequencia: Optional[str]
    inicio: date
    termino: Optional[date]
    orientacoes: Optional[str]
    medicamento_snapshot: Optional[dict]
    situacao: str
    anterior_id: Optional[str]
    motivo_versao: Optional[str]
    ativado_por: Optional[str]
    ativado_em: Optional[datetime]
    suspenso_por: Optional[str]
    suspenso_em: Optional[datetime]
    motivo_suspensao: Optional[str]
    encerrado_por: Optional[str]
    encerrado_em: Optional[datetime]
    motivo_encerramento: Optional[str]
    substituido_em: Optional[datetime]
    # 062 (#434): tipo de posologia e parametros do "a cada X horas" e do "se necessario".
    tipo_posologia: str = "horarios_fixos"
    intervalo_horas: Optional[int] = None
    sos_indicacao: Optional[str] = None
    sos_intervalo_minimo_min: Optional[int] = None
    sos_max_doses_24h: Optional[int] = None
    created_at: datetime
    programacao: Optional[C5ProgramacaoResponse] = None
    # 043 (#345): preenchido na criacao do rascunho, para a tela avisar cedo.
    alertas: list[C5AlertaPrescricao] = Field(default_factory=list)
    # #387 (E2.7): motivo da substituicao (da versao seguinte) e alertas confirmados.
    motivo_substituicao: Optional[str] = None
    alertas_confirmados: list[C5AlertaConfirmado] = Field(default_factory=list)
    # #435: so no SOS — o que foi dado do mesmo tratamento, para a tela da M4 (#437).
    sos_resumo: Optional[C5SosResumo] = None


class C5DoseResponse(BaseModel):
    id: str
    ilpi_id: str
    residente_id: str
    prescricao_id: str
    programacao_id: str
    previsto_em: datetime
    situacao: str
    pendente: bool
    cancelado_em: Optional[datetime]
    cancelado_por: Optional[str]
    motivo_cancelamento: Optional[str]
    created_at: datetime
    # 062 (#434): `sob_demanda` e a dose do SOS, criada junto da administracao (#435).
    origem: str = "programada"
    # #439: prevista durante a internacao (ausencia hospitalizacao): pausada, nao atrasada.
    pausada_internacao: bool = False
    # 063 (#435): por que o SOS foi preciso naquela hora.
    motivo_sob_demanda: Optional[str] = None


class C5AdministracaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    prescricao_id: str
    dose_prevista_id: str
    resultado: str
    ocorrido_em: datetime
    registrado_em: datetime
    executor_id: str
    quantidade_realizada: Optional[Decimal] = None
    justificativa: Optional[str] = None
    observacao: Optional[str] = None
    estornado_em: Optional[datetime] = None
    estornado_por: Optional[str] = None
    motivo_estorno: Optional[str] = None
    substitui_id: Optional[str] = None
    substituto: Optional["C5AdministracaoResponse"] = None
    # 048 (#372): divergencias confirmadas e a justificativa.
    divergencias: Optional[list[str]] = None
    justificativa_divergencia: Optional[str] = None
    # #11: so na listagem — nome do medicamento e de quem registrou.
    descricao: Optional[str] = None
    executor_nome: Optional[str] = None
    # R5 (#489): so na listagem — quem anulou ou corrigiu.
    estornado_por_nome: Optional[str] = None
    # E1.5 (#372): so na listagem — horario previsto, dose prescrita e se o estorno anulou (sem substituto).
    previsto_em: Optional[datetime] = None
    dose_prescrita: Optional[str] = None
    unidade: Optional[str] = None
    anulada: Optional[bool] = None
    # #435: origem da dose ("sob_demanda" = SOS) e o motivo, no registro sob demanda e na listagem.
    origem: Optional[str] = None
    motivo_sob_demanda: Optional[str] = None

    @field_validator("quantidade_realizada", mode="before")
    @classmethod
    def _normalize_qty(cls, v):
        if isinstance(v, Decimal):
            # Strip trailing zeros but keep at least one decimal normalization via normalize.
            # Quantize to remove fixed scale 4 from Numeric(14,4).
            try:
                normalized = v.normalize()
                # normalize() may use exponent; force plain fixed string then back to Decimal
                return Decimal(format(normalized, "f"))
            except Exception:
                return v
        return v


# ---- Sinal Vital (C.3: registro mínimo seguro, histórico imutável) ----
# Modelo colunar mantido (temperatura, pressao_*, frequencias, saturacao,
# glicemia, peso). Unidades implícitas por campo. Correção = novo INSERT;
# sem PUT, sem DELETE. Tenant/autoria vêm da sessão; o payload nunca decide.
class SinalVitalDados(BaseModel):
    # NaN/Infinity recusados na entrada (allow_inf_nan=False): o parser JSON do
    # Python os aceita; `ge=0` sozinho deixa passar +Infinity. Faixa clinica
    # nao e regra definida aqui.
    temperatura: Optional[float] = Field(None, allow_inf_nan=False)
    pressao_sistolica: Optional[int] = Field(None, ge=0)
    pressao_diastolica: Optional[int] = Field(None, ge=0)
    frequencia_cardiaca: Optional[int] = Field(None, ge=0)
    frequencia_respiratoria: Optional[int] = Field(None, ge=0)
    saturacao: Optional[int] = Field(None, ge=0, le=100)
    glicemia: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    peso: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    data: Optional[datetime] = None
    observacao: Optional[str] = None

    @model_validator(mode="after")
    def pelo_menos_um_sinal(self):
        vitais = (
            self.temperatura,
            self.pressao_sistolica,
            self.pressao_diastolica,
            self.frequencia_cardiaca,
            self.frequencia_respiratoria,
            self.saturacao,
            self.glicemia,
            self.peso,
        )
        if all(v is None for v in vitais):
            raise ValueError("Informe pelo menos um sinal vital")
        return self


class SinalVitalCreate(SinalVitalDados):
    residente_id: str


class EstornoClinico(BaseModel):
    # #339: motivo obrigatorio; tenant, autor e residente vem do original e da sessao.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    motivo: str = Field(min_length=1, max_length=2000)


class SinalVitalEstorno(EstornoClinico):
    substituto: Optional[SinalVitalDados] = None


class _EstornoLeitura(BaseModel):
    estornado_em: Optional[datetime] = None
    estornado_por: Optional[str] = None
    # #387 (E2.7, D6): o aviso de estorno diz quem estornou.
    estornado_por_nome: Optional[str] = None
    motivo_estorno: Optional[str] = None
    substitui_id: Optional[str] = None

class SinalVitalResponse(_EstornoLeitura, SinalVitalCreate):
    autor_id: Optional[str] = None
    # Leitura sem a restricao nova da entrada: registro gravado antes dela nao
    # pode derrubar a listagem.
    temperatura: Optional[float] = None
    glicemia: Optional[float] = None
    peso: Optional[float] = None
    id: str
    profissional: Optional[str] = None
    data: Optional[datetime] = None
    # E1.6 (#373): valores na faixa de alerta da ILPI, calculado na leitura (nada gravado).
    fora_da_faixa: list[dict[str, str]] = []
    class Config:
        from_attributes = True


class SinalVitalEstornoResponse(BaseModel):
    estornado: SinalVitalResponse
    substituto: Optional[SinalVitalResponse] = None

# ---- Intercorrencia ----
# 067 (#438, D1): categoria enumerada do evento adverso.
CategoriaIntercorrencia = Literal["queda", "lesao_pressao", "infeccao", "broncoaspiracao", "evasao", "outra"]


class IntercorrenciaDados(BaseModel):
    tipo: str = Field(min_length=1, max_length=100)
    # #438: obrigatoria na criacao e no substituto do estorno; `tipo` vira a descricao curta (D2).
    categoria: CategoriaIntercorrencia
    gravidade: Literal["leve", "moderada", "grave"]
    sbar_situacao: Optional[str] = None
    sbar_contexto: Optional[str] = None
    sbar_avaliacao: Optional[str] = None
    sbar_recomendacao: Optional[str] = None
    providencia: Optional[str] = None
    # B1: quando o evento realmente aconteceu. Opcional — omitido, o backend
    # assume o instante atual. `AwareDatetime` recusa datetime sem fuso (422),
    # mesmo contrato de ExecucaoCreate/C5Resultado. O limite de futuro e
    # aplicado no handler, junto do relogio do servidor.
    ocorrido_em: Optional[AwareDatetime] = None

    @field_validator("tipo")
    @classmethod
    def tipo_nao_vazio(cls, value):
        if not value.strip():
            raise ValueError("Tipo obrigatorio")
        return value.strip()


class IntercorrenciaCreate(IntercorrenciaDados):
    residente_id: str = Field(min_length=1, max_length=36)
    situacao: Literal["aberta"] = "aberta"
    desfecho: None = None


class IntercorrenciaEstorno(EstornoClinico):
    # #339 (D1 = b): intercorrencia nao e editada. O substituto e uma
    # intercorrencia nova, aberta, do mesmo residente; sem hora informada, vale a
    # do original (mesmo fato).
    substituto: Optional[IntercorrenciaDados] = None


class IntercorrenciaEncerrar(BaseModel):
    desfecho: str = Field(min_length=1)

    @field_validator("desfecho")
    @classmethod
    def desfecho_nao_vazio(cls, value):
        if not value.strip():
            raise ValueError("Desfecho obrigatorio")
        return value.strip()

class IntercorrenciaResponse(BaseModel):
    # Schema de leitura proprio, sem herdar da entrada (#110): redeclarar campo
    # nao desliga validador herdado. Antes da C.4 a entrada aceitava gravidade
    # ausente ou texto livre, situacao "Aberta"/NULL e tipo vazio; registro
    # legado nao pode derrubar a listagem. Tudo volta como gravado, sem strip,
    # sem normalizar e sem inferir. Mesmas chaves, na mesma ordem, da resposta
    # anterior.
    residente_id: str
    tipo: str
    # #438: o legado volta 'outra' (default da 067).
    categoria: Optional[str] = None
    gravidade: Optional[str] = None
    situacao: Optional[str] = None
    sbar_situacao: Optional[str] = None
    sbar_contexto: Optional[str] = None
    sbar_avaliacao: Optional[str] = None
    sbar_recomendacao: Optional[str] = None
    providencia: Optional[str] = None
    desfecho: Optional[str] = None
    # Persistido NOT NULL; o Optional aqui so acompanha o estilo do modulo.
    ocorrido_em: Optional[datetime] = None
    id: str
    responsavel: Optional[str] = None
    autor_id: Optional[str] = None
    # #339: estorno com substituto (041); vazio enquanto o registro vale.
    estornado_em: Optional[datetime] = None
    estornado_por: Optional[str] = None
    estornado_por_nome: Optional[str] = None
    motivo_estorno: Optional[str] = None
    substitui_id: Optional[str] = None
    # Timestamp tecnico de criacao do registro.
    data: Optional[datetime] = None
    class Config:
        from_attributes = True


class IntercorrenciaEstornoResponse(BaseModel):
    estornado: IntercorrenciaResponse
    substituto: Optional[IntercorrenciaResponse] = None

# ---- Documento (F5A-2C) ----
# A3/Issue #45: `arquivo` saiu da superfície gravável. É chave relativa de
# storage controlada pelo backend; anexar é ato dedicado
# (POST /documentos/{id}/arquivo), nunca campo de payload.
class DocumentoCreate(BaseModel):
    residente_id: str
    tipo: str
    numero: Optional[str] = None
    validade: Optional[date] = None
    obrigatorio: Optional[bool] = False
    responsavel_envio: Optional[str] = None

class DocumentoUpdate(BaseModel):
    tipo: Optional[str] = None
    numero: Optional[str] = None
    validade: Optional[date] = None
    obrigatorio: Optional[bool] = None
    # N5: dominio fechado so na entrada. "validado" fica de fora: so
    # POST /documentos/{id}/validar grava, com autoria e auditoria. A resposta
    # segue `str` para nao quebrar registros antigos.
    situacao: Optional[Literal["pendente", "rejeitado"]] = None
    responsavel_envio: Optional[str] = None

    @field_validator("situacao", mode="before")
    @classmethod
    def _situacao_sem_espacos(cls, v):
        # Preserva o .strip() que o PUT generico ja aplicava antes do N5.
        v = v.strip() if isinstance(v, str) else v
        if v == "validado":
            # Mantem o codigo do contrato H03 (#25) em vez do erro generico do
            # Literal: o cliente segue sabendo que deve usar o ato dedicado.
            from fastapi import HTTPException
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "DOCUMENTO_TRANSICAO_PROTEGIDA",
                    "message": "Transição de situação protegida; use POST /documentos/{id}/validar.",
                },
            )
        return v

class DocumentoResponse(BaseModel):
    id: str
    residente_id: Optional[str] = None
    tipo: str
    numero: Optional[str] = None
    # Lida do ORM para derivar `arquivo_presente`, mas nunca serializada: a
    # chave expõe o layout interno do storage e não serve ao cliente, que
    # baixa por GET /documentos/{id}/arquivo.
    arquivo: Optional[str] = Field(default=None, exclude=True)
    arquivo_nome_original: Optional[str] = None
    arquivo_mime: Optional[str] = None
    arquivo_tamanho: Optional[int] = None
    arquivo_hash: Optional[str] = None
    anexado_por: Optional[str] = None
    anexado_em: Optional[datetime] = None
    validade: Optional[date] = None
    obrigatorio: Optional[bool] = None
    situacao: Optional[str] = None
    responsavel_envio: Optional[str] = None
    validado_por: Optional[str] = None
    # #387 (E2.7): nome de quem validou, so na leitura.
    validado_por_nome: Optional[str] = None
    validado_em: Optional[datetime] = None
    created_at: Optional[datetime] = None

    @computed_field
    @property
    def arquivo_presente(self) -> bool:
        return bool(self.arquivo)

    class Config:
        from_attributes = True


class DocumentoValidar(BaseModel):
    # Ato dedicado (H0-3): não recebe dado de domínio do cliente. Tenant,
    # autoria e timestamp vêm exclusivamente da sessão/backend.
    model_config = ConfigDict(extra="forbid")


# ---- QuartoLeito (F5A-2D) ----
# #361: higienizacao = livre e indisponivel (alocar exige `livre`). Mesma lista do CHECK (045).
SITUACOES_LEITO = frozenset({"livre", "reservado", "bloqueado", "manutencao", "higienizacao", "inativo"})


class QuartoLeitoCreate(BaseModel):
    unidade: Optional[str] = None
    quarto: str = Field(..., min_length=1, max_length=50)
    leito: str = Field(..., min_length=1, max_length=50)
    acessibilidade: Optional[str] = None
    situacao: Optional[str] = "livre"

    @field_validator("situacao")
    @classmethod
    def validate_situacao(cls, v):
        allowed = SITUACOES_LEITO
        if v not in allowed:
            raise ValueError(f"situacao deve ser uma de: {sorted(allowed)}")
        return v

class QuartoLeitoUpdate(BaseModel):
    unidade: Optional[str] = None
    quarto: Optional[str] = Field(None, min_length=1, max_length=50)
    leito: Optional[str] = Field(None, min_length=1, max_length=50)
    acessibilidade: Optional[str] = None
    situacao: Optional[str] = None

    @field_validator("situacao")
    @classmethod
    def validate_situacao(cls, v):
        if v is None:
            return v
        allowed = SITUACOES_LEITO
        if v not in allowed:
            raise ValueError(f"situacao deve ser uma de: {sorted(allowed)}")
        return v

class CapacidadeLeitosResponse(BaseModel):
    # #361: capacidade licenciada (instituicoes.capacidade, pode ser nula) x leitos nao inativos.
    capacidade: Optional[int] = None
    leitos_ativos: int
    acima: bool


class QuartoLeitoResponse(BaseModel):
    id: str
    instituicao_id: str
    unidade: Optional[str] = None
    quarto: str
    leito: str
    capacidade: int
    acessibilidade: Optional[str] = None
    residente_atual_id: Optional[str] = None
    situacao: str
    data_ocupacao: Optional[datetime] = None
    created_at: Optional[datetime] = None
    class Config:
        from_attributes = True

class QuartoLeitoAlocar(BaseModel):
    residente_id: str

class QuartoLeitoLiberar(BaseModel):
    pass

class TransferenciaRequest(BaseModel):
    residente_id: str
    novo_leito_id: str
    motivo: Optional[str] = None


# ---- OcupacaoHistorico (F5A-2D) ----
class OcupacaoHistoricoResponse(BaseModel):
    id: str
    instituicao_id: str
    residente_id: str
    quarto_leito_id: str
    data_entrada: datetime
    data_saida: Optional[datetime] = None
    tipo_movimentacao: str
    motivo: Optional[str] = None
    usuario_id: str
    created_at: Optional[datetime] = None
    class Config:
        from_attributes = True


# ---- Ausencia (F5A-2D) ----
class AusenciaCreate(BaseModel):
    residente_id: str
    quarto_leito_id: Optional[str] = None
    tipo: str
    motivo: str = Field(..., min_length=1)
    observacoes: Optional[str] = None

    @field_validator("tipo")
    @classmethod
    def validate_tipo(cls, v):
        allowed = {"hospitalizacao", "saida_temporaria"}
        if v not in allowed:
            raise ValueError(f"tipo deve ser uma de: {sorted(allowed)}")
        return v

class AusenciaUpdate(BaseModel):
    quarto_leito_id: Optional[str] = None
    motivo: Optional[str] = None
    observacoes: Optional[str] = None

class AusenciaEncerrar(BaseModel):
    pass

class AusenciaResponse(BaseModel):
    id: str
    instituicao_id: str
    residente_id: str
    quarto_leito_id: Optional[str] = None
    tipo: str
    data_inicio: datetime
    data_fim: Optional[datetime] = None
    motivo: str
    observacoes: Optional[str] = None
    usuario_id: str
    created_at: Optional[datetime] = None
    class Config:
        from_attributes = True


# ---- Avaliacao (F5A-3A1) ----
class AvaliacaoDados(BaseModel):
    # #354 (D3): com ``instrumento_codigo`` (escala do catalogo) o cliente envia
    # so ``respostas`` (item -> opcao); tipo/instrumento canonicos, pontuacao e
    # classificacao vem do servidor. Sem ele, a avaliacao segue livre
    # ("informado") e ``tipo`` e obrigatorio.
    instrumento_codigo: Optional[str] = Field(None, min_length=1, max_length=30)
    tipo: Optional[str] = Field(None, min_length=1)
    instrumento: Optional[str] = None
    respostas: Optional[Union[dict[str, str], str]] = None
    # NaN/Infinity nao sao pontuacao: o parser JSON do Python os aceita e eles
    # chegavam ao banco. So a entrada e restrita; na avaliacao livre a faixa
    # depende da escala e nao e regra definida aqui.
    pontuacao: Optional[float] = Field(None, allow_inf_nan=False)
    classificacao: Optional[str] = None
    data: Optional[datetime] = None
    validade: Optional[date] = None
    observacoes: Optional[str] = None

    @model_validator(mode="after")
    def tipo_na_avaliacao_livre(self):
        if self.instrumento_codigo is None and not (self.tipo or "").strip():
            raise ValueError("tipo é obrigatório na avaliação fora do catálogo")
        return self


class AvaliacaoCreate(AvaliacaoDados):
    residente_id: str


class AvaliacaoEstorno(EstornoClinico):
    # #339: avaliacao nao e editada; o substituto e uma avaliacao nova.
    substituto: Optional[AvaliacaoDados] = None


class AvaliacaoResponse(_EstornoLeitura, AvaliacaoCreate):
    autor_id: Optional[str] = None
    # Leitura sem a restricao da entrada: registro gravado antes dela nao pode
    # derrubar a listagem.
    tipo: str
    respostas: Optional[str] = None
    pontuacao: Optional[float] = None
    instrumento_codigo: Optional[str] = None
    instrumento_versao: Optional[str] = None
    escore_origem: Literal["calculado", "informado"] = "informado"
    # E1.8 (#374, P8): so a Katz origina grau; a calculada sugere (aviso, nao decide).
    origina_grau: bool = False
    grau_sugerido: Optional[str] = None
    avd_dependentes: Optional[int] = None

    @model_validator(mode="after")
    def tipo_na_avaliacao_livre(self):
        from .escalas import grau_da_avaliacao
        self.origina_grau, self.grau_sugerido, self.avd_dependentes = grau_da_avaliacao(self)
        return self
    id: str
    profissional: Optional[str] = None
    data: Optional[datetime] = None
    created_at: Optional[datetime] = None
    class Config:
        from_attributes = True


class EscalaOpcao(BaseModel):
    codigo: str
    texto: str
    pontos: int


class EscalaItem(BaseModel):
    codigo: str
    texto: str
    opcoes: list[EscalaOpcao]


class EscalaFaixa(BaseModel):
    min: int
    max: int
    classificacao: str


class EscalaInstrumento(BaseModel):
    # #354: catalogo versionado (src/application/escalas.py), so leitura.
    codigo: str
    versao: str
    tipo: str
    instrumento: str
    nome: str
    descricao: str
    itens: list[EscalaItem]
    faixas: list[EscalaFaixa]
    pontuacao_minima: int
    pontuacao_maxima: int


class AvaliacaoEstornoResponse(BaseModel):
    estornado: AvaliacaoResponse
    substituto: Optional[AvaliacaoResponse] = None


# ---- GrauDependencia (F5A-3A2: fonte única oficial) ----
GRAU_CLASSIFICACOES = ("Grau I", "Grau II", "Grau III")

class GrauDependenciaCreate(BaseModel):
    # Confirmação humana explícita. confirmado_por/ilpi_id NUNCA vêm do
    # payload: derivados de SecurityContext. origem=migracao rejeitada.
    residente_id: str
    classificacao: Literal["Grau I", "Grau II", "Grau III"]
    origem: Literal["avaliacao", "manual"]
    avaliacao_id: Optional[str] = None
    validade: Optional[date] = None
    justificativa: str = Field(..., min_length=1)
    # E1.8 (#374, P8 = avisar): escolha diferente do grau sugerido pela Katz exige ciencia explicita.
    ciente_divergencia: bool = False

    @field_validator("justificativa")
    @classmethod
    def justificativa_nao_vazia(cls, v):
        texto = (v or "").strip()
        if not texto:
            raise ValueError("Justificativa obrigatória")
        return texto

    @model_validator(mode="after")
    def coerencia_origem_avaliacao(self):
        if self.origem == "avaliacao" and not self.avaliacao_id:
            raise ValueError("origem=avaliacao exige avaliacao_id")
        if self.origem == "manual" and self.avaliacao_id:
            raise ValueError("origem=manual não aceita avaliacao_id")
        return self


class GrauDependenciaRevogar(BaseModel):
    motivo: str = Field(..., min_length=1)

    @field_validator("motivo")
    @classmethod
    def motivo_nao_vazio(cls, v):
        texto = (v or "").strip()
        if not texto:
            raise ValueError("Motivo da revogação obrigatório")
        return texto


class GrauDependenciaResponse(BaseModel):
    id: str
    ilpi_id: str
    residente_id: str
    classificacao: str
    sugestao_classificacao: Optional[str] = None
    origem: str
    avaliacao_id: Optional[str] = None
    justificativa: str
    confirmado_por: Optional[str] = None
    confirmado_em: Optional[datetime] = None
    validade: Optional[date] = None
    situacao: str
    superseded_by: Optional[str] = None
    motivo_revogacao: Optional[str] = None
    class Config:
        from_attributes = True


# ---- PAIS / Plano de Cuidados (D.1) ----
# Fonte única: planos_cuidados + pais_necessidades/metas/intervencoes.
# Tenant e autoria vêm da sessão; payload nunca decide ilpi/autor.
class D1Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanoCuidadosCreate(D1Input):
    residente_id: str
    data_inicial: date
    data_final: Optional[date] = None
    objetivos: Optional[str] = None

    @model_validator(mode="after")
    def datas_coerentes(self):
        if self.data_final is not None and self.data_final < self.data_inicial:
            raise ValueError("data_final anterior a data_inicial")
        return self


class PlanoCuidadosPatch(D1Input):
    # Edição controlada de rascunho/em_elaboracao. situacao aqui só permite
    # a promoção rascunho -> em_elaboracao; demais transições são ações.
    data_inicial: Optional[date] = None
    data_final: Optional[date] = None
    objetivos: Optional[str] = None
    situacao: Optional[Literal["em_elaboracao"]] = None


class FuncionarioRef(D1Input):
    funcionario_id: Annotated[str, Field(min_length=1, max_length=36)]


class MotivoEncerramento(D1Input):
    motivo: Annotated[str, Field(min_length=1)]
    funcionario_id: Annotated[str, Field(min_length=1, max_length=36)]


class NovaVersao(D1Input):
    motivo: Annotated[str, Field(min_length=1)]


# E3.6 (D42, P18 padrão): gravidade da necessidade e prioridade da intervenção
# usam só os valores que já existiam ("Baixa", "Média", "Alta" do Programar
# horários). Texto antigo já gravado continua como está (nada é descartado);
# só o que é criado ou alterado agora passa pela lista.
NIVEIS_PAIS = ("baixa", "media", "alta")


def _nivel_pais(valor):
    if valor is None:
        return None
    chave = normalize("NFKD", str(valor)).encode("ascii", "ignore").decode().strip().lower()
    if chave not in NIVEIS_PAIS:
        raise PydanticCustomError("nivel_pais", "Escolha baixa, média ou alta.")
    return chave


NivelPais = Annotated[Optional[str], BeforeValidator(_nivel_pais)]


# #417 (P18, decisão do PO): frequência da intervenção e perfil responsável
# (intervenção e programação) também saem de lista fixa. O perfil responsável
# é só a equipe técnica, pelas chaves dos perfis padrão. Texto antigo segue
# legível; só o que é criado ou alterado agora passa pela lista.
FREQUENCIAS_PAIS = ("diaria", "semanal", "quinzenal", "mensal", "trimestral", "sob_demanda")
PERFIS_RESPONSAVEIS_PAIS = ("enfermagem", "medico", "responsavel_tecnico", "fisioterapeuta", "nutricionista",
                            "psicologo", "assistente_social")
# #417: refeição da intervenção; com ela, o registro pergunta "Quanto comeu".
REFEICOES_PAIS = ("DESJEJUM", "COLACAO", "ALMOCO", "LANCHE_TARDE", "JANTAR", "CEIA")


def _da_lista(opcoes: tuple[str, ...], codigo: str, mensagem: str, maiusculo: bool = False):
    def validar(valor):
        if valor is None:
            return None
        chave = "_".join(normalize("NFKD", str(valor)).encode("ascii", "ignore").decode().split())
        chave = chave.upper() if maiusculo else chave.lower()
        if chave not in opcoes:
            raise PydanticCustomError(codigo, mensagem)
        return chave
    return validar


FrequenciaPais = Annotated[Optional[str], BeforeValidator(_da_lista(
    FREQUENCIAS_PAIS, "frequencia_pais", "Escolha a frequência da lista: diária, semanal, quinzenal, mensal, trimestral ou sob demanda."))]
PerfilResponsavelPais = Annotated[Optional[str], BeforeValidator(_da_lista(
    PERFIS_RESPONSAVEIS_PAIS, "perfil_responsavel_pais",
    "Escolha o perfil responsável da equipe técnica: Enfermagem, Médico, RT, Fisioterapia, Nutrição, Psicologia ou Serviço Social."))]
RefeicaoPais = Annotated[Optional[str], BeforeValidator(_da_lista(
    REFEICOES_PAIS, "refeicao_pais", "Escolha a refeição da lista.", maiusculo=True))]
# S6.1 (#464): tipo do cuidado; decide os campos rápidos da execução (cuidado_detalhes).
TipoCuidado = Annotated[Optional[str], BeforeValidator(_da_lista(
    TIPOS_CUIDADO, "tipo_cuidado", "Escolha o tipo de cuidado da lista."))]


class NecessidadeCreate(D1Input):
    descricao: Annotated[str, Field(min_length=1)]
    categoria: Optional[Annotated[str, Field(max_length=100)]] = None
    gravidade: NivelPais = None
    evidencias: Optional[str] = None
    origem: Literal["manual", "avaliacao", "grau_dependencia", "intercorrencia"] = "manual"
    referencia_id: Optional[str] = None

    @model_validator(mode="after")
    def referencia_coerente(self):
        if self.origem == "manual" and self.referencia_id:
            raise ValueError("origem=manual não aceita referencia_id")
        if self.origem != "manual" and not self.referencia_id:
            raise ValueError("origem referenciada exige referencia_id")
        return self


class NecessidadePatch(D1Input):
    descricao: Optional[Annotated[str, Field(min_length=1)]] = None
    categoria: Optional[Annotated[str, Field(max_length=100)]] = None
    gravidade: NivelPais = None
    evidencias: Optional[str] = None
    situacao: Optional[Literal["ativa", "inativa"]] = None


class MetaCreate(D1Input):
    descricao: Annotated[str, Field(min_length=1)]
    necessidade_id: Optional[str] = None
    indicador: Optional[Annotated[str, Field(max_length=255)]] = None
    valor_esperado: Optional[Annotated[str, Field(max_length=255)]] = None
    prazo: Optional[date] = None
    responsavel_funcionario_id: Optional[str] = None


class MetaPatch(D1Input):
    descricao: Optional[Annotated[str, Field(min_length=1)]] = None
    necessidade_id: Optional[str] = None
    indicador: Optional[Annotated[str, Field(max_length=255)]] = None
    valor_esperado: Optional[Annotated[str, Field(max_length=255)]] = None
    prazo: Optional[date] = None
    responsavel_funcionario_id: Optional[str] = None
    situacao: Optional[Literal["ativa", "inativa"]] = None


class IntervencaoCreate(D1Input):
    descricao: Annotated[str, Field(min_length=1)]
    necessidade_id: Optional[str] = None
    frequencia: FrequenciaPais = None
    horario: Optional[Annotated[str, Field(max_length=20)]] = None
    perfil_responsavel: PerfilResponsavelPais = None
    profissional_designado_id: Optional[str] = None
    prioridade: NivelPais = None
    instrucoes: Optional[str] = None
    refeicao: RefeicaoPais = None
    tipo_cuidado: TipoCuidado = None


class IntervencaoPatch(D1Input):
    descricao: Optional[Annotated[str, Field(min_length=1)]] = None
    necessidade_id: Optional[str] = None
    frequencia: FrequenciaPais = None
    horario: Optional[Annotated[str, Field(max_length=20)]] = None
    perfil_responsavel: PerfilResponsavelPais = None
    profissional_designado_id: Optional[str] = None
    prioridade: NivelPais = None
    instrucoes: Optional[str] = None
    refeicao: RefeicaoPais = None
    tipo_cuidado: TipoCuidado = None
    situacao: Optional[Literal["ativa", "inativa"]] = None


class NecessidadeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    plano_id: str
    categoria: Optional[str] = None
    descricao: str
    gravidade: Optional[str] = None
    evidencias: Optional[str] = None
    origem: str
    situacao: str
    created_at: Optional[datetime] = None


class MetaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    plano_id: str
    necessidade_id: Optional[str] = None
    descricao: str
    indicador: Optional[str] = None
    valor_esperado: Optional[str] = None
    prazo: Optional[date] = None
    responsavel_funcionario_id: Optional[str] = None
    responsavel_nome: Optional[str] = None
    situacao: str
    created_at: Optional[datetime] = None


class IntervencaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    plano_id: str
    necessidade_id: Optional[str] = None
    descricao: str
    frequencia: Optional[str] = None
    horario: Optional[str] = None
    perfil_responsavel: Optional[str] = None
    profissional_designado_id: Optional[str] = None
    prioridade: Optional[str] = None
    instrucoes: Optional[str] = None
    refeicao: Optional[str] = None
    tipo_cuidado: Optional[str] = None
    situacao: str
    created_at: Optional[datetime] = None


class PlanoCuidadosResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    versao: int
    objetivos: Optional[str] = None
    data_inicial: date
    data_final: Optional[date] = None
    situacao: str
    autor_id: Optional[str] = None
    revisor_funcionario_id: Optional[str] = None
    aprovador_funcionario_id: Optional[str] = None
    # E2.3 (#381): nomes resolvidos no backend.
    revisor_nome: Optional[str] = None
    aprovador_nome: Optional[str] = None
    # #473: registro profissional do aprovador no ato ("COREN 123456/SP"); None em plano antigo.
    aprovador_registro: Optional[str] = None
    aprovador_snapshot_nome: Optional[str] = None
    aprovador_snapshot_conselho: Optional[str] = None
    aprovador_snapshot_numero: Optional[str] = None
    aprovador_snapshot_uf: Optional[str] = None
    revisado_em: Optional[datetime] = None
    aprovado_em: Optional[datetime] = None
    motivo_encerramento: Optional[str] = None
    encerrado_em: Optional[datetime] = None
    anterior_id: Optional[str] = None
    motivo_versao: Optional[str] = None
    superseded_by: Optional[str] = None
    # Revalidação 16/12: versão seguinte já criada (em elaboração ou não). Com ela,
    # esta não aceita outra nova versão (bifurcação) e a tela leva até a seguinte.
    sucessora_id: Optional[str] = None
    sucessora_versao: Optional[int] = None
    lock_version: int = 0
    created_at: Optional[datetime] = None
    necessidades: list[NecessidadeResponse] = []
    metas: list[MetaResponse] = []
    intervencoes: list[IntervencaoResponse] = []


# ---- Rotina assistencial (D.2) ----
# Programação nasce SOMENTE de ação humana explícita sobre Intervenção do
# PAIS vigente. Tenant/autor/executor vêm da sessão; payload nunca decide.
class D2Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProgramacaoCreate(D2Input):
    plano_id: str
    intervencao_id: str
    horarios: list[Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]] = Field(min_length=1, max_length=48)
    # E1.1 (#371): ignorado; o horario e interpretado no fuso da ILPI. Mantido por compatibilidade.
    timezone: Optional[Annotated[str, Field(min_length=1, max_length=100)]] = None
    vigencia_inicio: AwareDatetime
    vigencia_fim: Optional[AwareDatetime] = None
    perfil_responsavel: PerfilResponsavelPais = None
    funcionario_designado_id: Optional[str] = None
    prioridade: Literal["baixa", "media", "alta"] = "media"

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Fuso horário inválido")
        return value

    @model_validator(mode="after")
    def valid_schedule(self):
        if len(set(self.horarios)) != len(self.horarios):
            raise ValueError("Há horários repetidos. Informe cada horário uma vez só")
        if self.vigencia_fim is not None and self.vigencia_fim <= self.vigencia_inicio:
            raise ValueError("O fim deve ser depois do início")
        return self


class ProgramacaoLote(BaseModel):
    """E5.2: programações de várias intervenções de um mesmo PAIS, de uma vez (tudo ou nada)."""
    itens: list[ProgramacaoCreate] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def um_plano_uma_vez_cada(self):
        if len({item.plano_id for item in self.itens}) != 1:
            raise ValueError("Programe de uma vez só as intervenções de um mesmo plano")
        intervencoes = [item.intervencao_id for item in self.itens]
        if len(set(intervencoes)) != len(intervencoes):
            raise ValueError("A mesma intervenção aparece mais de uma vez; junte os horários num item só")
        return self


class ProgramacaoPatch(D2Input):
    # Edição controlada da programacao ativa. horarios/timezone são
    # imutáveis após a criação (nova programação em vez de reescrita).
    vigencia_fim: Optional[AwareDatetime] = None
    perfil_responsavel: PerfilResponsavelPais = None
    funcionario_designado_id: Optional[str] = None
    prioridade: Optional[Literal["baixa", "media", "alta"]] = None


class ProgramacaoCancel(D2Input):
    motivo: Annotated[str, Field(min_length=1)]


class OcorrenciaCancel(D2Input):
    motivo: Annotated[str, Field(min_length=1)]


class ExecucaoCreate(D2Input):
    ocorrencia_id: str
    resultado: Literal["executada", "recusada", "omitida"]
    ocorrido_em: AwareDatetime
    observacao: Optional[str] = None
    justificativa: Optional[Annotated[str, Field(min_length=1)]] = None
    # G4 (D6): quanto da refeicao foi consumido; opcional, so com "executada".
    percentual_consumido: Optional[Literal[0, 25, 50, 75, 100]] = None
    # S6.1 (#464): campos rápidos do tipo de cuidado; a API valida pelo tipo da intervenção.
    detalhes: Optional[dict[str, Any]] = None
    # E1.4 (#372): justificativa quando a API aponta registro fora da janela.
    justificativa_divergencia: Optional[Annotated[str, Field(min_length=1, max_length=2000)]] = None

    @model_validator(mode="after")
    def outcome_fields(self):
        if self.resultado != "executada" and not self.justificativa:
            raise ValueError("Informe o motivo da recusa ou de não ter sido feito")
        if self.resultado != "executada" and self.percentual_consumido is not None:
            raise ValueError("Quanto comeu só vale para cuidado realizado")
        if self.resultado != "executada" and self.detalhes:
            raise ValueError("Os detalhes do cuidado só valem para cuidado realizado")
        return self


class ExecucaoEstorno(D2Input):
    motivo: Annotated[str, Field(min_length=1)]
    substituto: Optional[ExecucaoCreate] = None


class ProgramacaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    plano_id: str
    intervencao_id: str
    autor_id: str
    horarios: list[str]
    timezone: str
    vigencia_inicio: datetime
    vigencia_fim: Optional[datetime] = None
    cobertura_ate: Optional[datetime] = None
    perfil_responsavel: Optional[str] = None
    funcionario_designado_id: Optional[str] = None
    prioridade: str
    situacao: str
    lock_version: int = 0
    created_at: Optional[datetime] = None


class OcorrenciaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    plano_id: str
    intervencao_id: str
    programacao_id: str
    previsto_em: datetime
    situacao: str
    pendente: bool = True
    pausada_internacao: bool = False  # #439
    cancelado_em: Optional[datetime] = None
    cancelado_por: Optional[str] = None
    motivo_cancelamento: Optional[str] = None
    created_at: Optional[datetime] = None


class ExecucaoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ilpi_id: str
    residente_id: str
    programacao_id: str
    ocorrencia_id: str
    resultado: str
    ocorrido_em: datetime
    registrado_em: datetime
    executor_id: str
    observacao: Optional[str] = None
    justificativa: Optional[str] = None
    percentual_consumido: Optional[int] = None
    detalhes: Optional[dict[str, Any]] = None
    # 048 (#372): divergencias confirmadas e a justificativa.
    divergencias: Optional[list[str]] = None
    justificativa_divergencia: Optional[str] = None
    estornado_em: Optional[datetime] = None
    estornado_por: Optional[str] = None
    motivo_estorno: Optional[str] = None
    substitui_id: Optional[str] = None
    substituto: Optional["ExecucaoResponse"] = None
    # UX-01F: só na listagem — descrição da intervenção e nome de quem registrou.
    descricao: Optional[str] = None
    # #417: refeição da intervenção; a correção pergunta "Quanto comeu" com ela.
    refeicao: Optional[str] = None
    # S6.1 (#464): tipo da intervenção; a correção pergunta os mesmos campos rápidos.
    tipo_cuidado: Optional[str] = None
    executor_nome: Optional[str] = None
    created_at: Optional[datetime] = None


class PlantaoItem(BaseModel):
    origem: Literal["cuidado", "medicacao", "intercorrencia"]
    registro_id: str
    residente_id: str
    descricao: str
    previsto_em: Optional[datetime] = None
    prioridade: Optional[str] = None
    # #417: refeição da intervenção (cuidado); com ela o registro pergunta "Quanto comeu".
    refeicao: Optional[str] = None
    # S6.1 (#464): tipo da intervenção (cuidado); com ele o registro mostra os campos rápidos.
    tipo_cuidado: Optional[str] = None
    # G3: "Ala B · Quarto 12 · Leito A" do leito ocupado; None sem leito.
    local: Optional[str] = None
    # UX-01E: grau de dependência ATIVO ("Grau I" | "Grau II" | "Grau III"); None sem grau.
    grau: Optional[str] = None
    # E1.3 (#372): so em dose — medicamento, dose, unidade e via prescritos.
    medicacao: Optional[dict[str, Optional[str]]] = None


# ---- Matriz institucional (S.1) ----
# Atribuição explícita de perfis institucionais. Profissão/cargo nunca
# concede permissão; anti-escalation no endpoint ("só conceda o que possui").
class S1Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


S1_PERFIL_CHAVES = Literal["cuidador", "enfermagem", "medico", "responsavel_tecnico", "administrativo"]


class MatrizAtribuir(S1Input):
    usuario_id: str
    perfil_chave: S1_PERFIL_CHAVES


class MatrizRevogar(S1Input):
    usuario_id: str
    perfil_chave: S1_PERFIL_CHAVES


class MatrizPerfilResponse(BaseModel):
    chave: str
    nome: str
    descricao: Optional[str] = None
    clone_id: Optional[str] = None
    permissoes: list[str] = []


# ---- #15 (034, D3 = opcao B): transicao das escritas clinicas do ilpi_admin ----

class TransicaoClinicaResponse(BaseModel):
    afeta_esta_sessao: bool
    prazo: Optional[datetime] = None
    em_carencia: bool
    perfil_clinico_atribuido: bool
    escritas_retiradas: list[str]


class TransicaoClinicaIlpi(BaseModel):
    ilpi_id: str
    nome: str
    situacao: Optional[str] = None
    prazo: Optional[datetime] = None
    em_carencia: bool
    perfil_clinico_atribuido: bool
    escritas_que_o_administrador_perde: list[str]


# UX-NAV-5 (#302): mapa da rotina do turno (projeção de leitura).
class MapaResidente(BaseModel):
    id: str
    nome: str
    ala: Optional[str] = None
    local: Optional[str] = None


class MapaItem(BaseModel):
    origem: Literal["cuidado", "medicacao"]
    registro_id: str
    residente_id: str
    descricao: str
    previsto_em: datetime
    situacao: Literal["concluido", "ressalva", "pendente", "atrasado", "nao_se_aplica"]


class MapaRotina(BaseModel):
    dia: date
    turno: Literal["manha", "tarde", "noite"]
    inicio: datetime
    fim: datetime
    fuso: str
    agora: datetime
    ve_medicacao: bool
    residentes: list[MapaResidente]
    itens: list[MapaItem]


# ---- #344: alergias estruturadas do residente ----
AlergiaTipo = Literal["medicamento", "alimento", "outro", "nenhuma_conhecida"]
AlergiaGravidade = Literal["leve", "moderada", "grave", "desconhecida"]


class AlergiaCreate(C5Input):
    """Tenant e autor vem da sessao; extras sao recusados (422)."""
    residente_id: C5ShortText
    tipo: AlergiaTipo
    substancia: Optional[C5Text] = None
    gravidade: Optional[AlergiaGravidade] = None
    reacao: Optional[Annotated[str, Field(min_length=1, max_length=2000)]] = None

    @model_validator(mode="after")
    def conteudo(self):
        if self.tipo == "nenhuma_conhecida":
            if self.substancia is not None or self.gravidade is not None or self.reacao is not None:
                raise ValueError("'Nega alergias conhecidas' nao leva substancia, gravidade nem reacao")
        else:
            if self.substancia is None:
                raise ValueError("Substancia obrigatoria")
            if self.gravidade is None:
                raise ValueError("Gravidade obrigatoria (use 'desconhecida' se nao souber)")
        return self


class AlergiaInativacao(C5Input):
    motivo: Annotated[str, Field(min_length=1, max_length=2000)]


class AlergiaResponse(BaseModel):
    # E1.7 (#374): quem registrou, para a tela (resolvido do usuario autor).
    autor_nome: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)
    id: str
    residente_id: str
    tipo: str
    substancia: Optional[str]
    gravidade: Optional[str]
    reacao: Optional[str]
    autor_id: str
    created_at: Optional[datetime]
    inativada_em: Optional[datetime]
    inativada_por: Optional[str]
    motivo_inativacao: Optional[str]
    ativa: bool


# ---- Dimensionamento (#362, Sprint 3) ----
# D5: categoria assistencial do funcionario; descreve, nao concede permissao.
CategoriaAssistencial = Literal["cuidador", "tecnico_enfermagem", "enfermeiro", "outra", "nao_assistencial"]


class CategoriaFuncionarioDefinir(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categoria: Optional[CategoriaAssistencial]  # nulo = sem categoria


class CategoriaFuncionarioResposta(BaseModel):
    funcionario_id: str
    funcionario_nome: str
    situacao: str
    categoria: Optional[str]
    atualizado_por: Optional[str]
    atualizado_em: Optional[datetime]


GrauOficial = Literal["Grau I", "Grau II", "Grau III"]
GRAUS_OFICIAIS = ("Grau I", "Grau II", "Grau III")


class RequisitoDimensionamento(BaseModel):
    """Um requisito da regra: quais categorias contam, em quais turnos e quantos residentes
    por profissional em cada grau. Os numeros sao da ILPI (RT), nunca do codigo."""
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(..., min_length=1, max_length=80)
    categorias: list[Literal["cuidador", "tecnico_enfermagem", "enfermeiro", "outra"]] = Field(..., min_length=1)
    turno_ids: list[str] = Field(..., min_length=1, max_length=20)
    residentes_por_profissional: dict[GrauOficial, int]
    minimo: int = Field(1, ge=0, le=100)

    @field_validator("nome")
    @classmethod
    def _nome(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("nome obrigatório")
        return v

    @model_validator(mode="after")
    def _coerente(self):
        if len(set(self.categorias)) != len(self.categorias):
            raise ValueError("categoria repetida")
        if len(set(self.turno_ids)) != len(self.turno_ids):
            raise ValueError("turno repetido")
        if set(self.residentes_por_profissional) != set(GRAUS_OFICIAIS):
            raise ValueError("informe residentes por profissional para Grau I, Grau II e Grau III")
        if any(not 1 <= n <= 1000 for n in self.residentes_por_profissional.values()):
            raise ValueError("residentes por profissional deve estar entre 1 e 1000")
        return self


class RegraDimensionamentoCriar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requisitos: list[RequisitoDimensionamento] = Field(..., min_length=1, max_length=20)
    referencia_normativa: str = Field(..., min_length=3, max_length=500)
    justificativa: str = Field(..., min_length=3, max_length=2000)

    @field_validator("referencia_normativa", "justificativa")
    @classmethod
    def _texto(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("texto obrigatório")
        return v

    @model_validator(mode="after")
    def _nomes_unicos(self):
        nomes = [r.nome.casefold() for r in self.requisitos]
        if len(set(nomes)) != len(nomes):
            raise ValueError("nome de requisito repetido")
        return self


class RegraDimensionamentoResposta(BaseModel):
    id: str
    versao: int
    situacao: str
    requisitos: list[RequisitoDimensionamento]
    referencia_normativa: str
    justificativa: str
    criado_por: str
    criado_por_nome: Optional[str] = None
    created_at: Optional[datetime] = None
    substituida_em: Optional[datetime] = None


class DimensionamentoResidentes(BaseModel):
    ativos: int
    por_grau: dict[str, int]
    sem_grau: int
    graus_vencidos: int


class DimensionamentoItem(BaseModel):
    requisito: str
    requisito_indice: int
    categorias: list[str]
    turno_id: str
    turno_nome: str
    inicio: datetime
    fim: datetime
    necessario: int
    escalados: int
    sem_categoria: int
    faltam: int
    situacao: Literal["suficiente", "insuficiente"]
    presentes: Optional[int] = None


class DimensionamentoResposta(BaseModel):
    data: date
    fuso: str
    configurado: bool
    regra_versao: Optional[int] = None
    referencia_normativa: Optional[str] = None
    parcial: bool = False
    residentes: Optional[DimensionamentoResidentes] = None
    itens: list[DimensionamentoItem] = []
    escalas_sem_turno: int = 0
    turnos_inativos: int = 0
    gerado_em: datetime
