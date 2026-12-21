"""Security context and authorization guards for the RBAC core.

The access token identifies an authenticated user only.  Institutional and
profile context is resolved from the database on every context load; request
selectors are merely validated hints and never become authorization data by
themselves.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..infrastructure.database import get_db
from ..infrastructure.models import (
    Funcionario,
    Instituicao,
    Perfil,
    PerfilPermissao,
    Permissao,
    TransicaoAdminClinico,
    User,
    UsuarioIlpiPerfil,
)
from .auth import (
    AUTH_CONTEXT_REQUIRED,
    AUTHENTICATION_REQUIRED,
    decode_access_token,
    get_current_user,
    request_access_token,
)


logger = logging.getLogger("facilpi.security")

GLOBAL_SCOPE = "global"
ILPI_SCOPE = "ilpi"

GLOBAL_SCOPE_REQUIRED = "GLOBAL_SCOPE_REQUIRED"
ILPI_CONTEXT_REQUIRED = "ILPI_CONTEXT_REQUIRED"
PROFILE_SELECTION_REQUIRED = "PROFILE_SELECTION_REQUIRED"
PERMISSION_DENIED = "PERMISSION_DENIED"
RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
PERMISSION_CATALOG_PENDING = "PERMISSION_CATALOG_PENDING"
FIRST_PASSWORD_CHANGE_REQUIRED = "FIRST_PASSWORD_CHANGE_REQUIRED"
ILPI_INATIVA = "ILPI_INATIVA"

# GATE-1: grafia canonica de `instituicoes.situacao` para ILPI inativa. O CHECK
# historico da tabela aceita 'INATIVA' e 'inativa' no mesmo banco, por isso a
# comparacao normaliza antes de decidir.
ILPI_SITUACAO_INATIVA = "INATIVA"

# GATE-2: grafias de rascunho reconhecidas. Somente estas — `SUSPENSA` segue
# NAO AVALIADA e com o comportamento atual, e as grafias legadas de onboarding
# ('ONBOARDING_IN_PROGRESS', 'READY_FOR_ACTIVATION') tambem nao foram avaliadas:
# nenhuma delas e escrita pelo codigo atual, que cria ILPI em ILPI_RASCUNHO.
ILPI_SITUACAO_RASCUNHO = frozenset({"ILPI_RASCUNHO", "RASCUNHO"})

# GATE-2: em RASCUNHO a instituicao ainda esta sendo montada — pode receber
# configuracao administrativa, nao operacao assistencial.
#
# ALLOWLIST, e nao denylist, por uma razao especifica: aqui o eixo e o MODULO, e
# o desconhecido e o modulo clinico que ainda nao existe. Com denylist, o modulo
# criado no proximo ciclo nasceria liberado em rascunho ate alguem lembrar de
# lista-lo; com allowlist ele nasce bloqueado e so abre por decisao explicita.
# (No GATE-1 o eixo era a SITUACAO e os valores desconhecidos eram grafias
# legadas ja existentes, por isso la a denylist e que era o lado seguro.)
#
# `quartos_leitos` NAO esta aqui, e a razao merece registro: a planta fisica
# seria setup legitimo, mas `quartos_leitos:atualizar` e a MESMA chave de
# `alocar_residente`, `liberar_leito` e `transferir_residente`, e
# `quartos_leitos:ler` habilita `origem=ocupacao` no Prontuario. Nao existe hoje
# fronteira por modulo ou por chave que conceda estrutura sem conceder operacao.
# Divida registrada: QUARTOS_LEITOS_SETUP_SPLIT = OPEN — separar configuracao de
# ocupacao exigiria nova permission key e migration, fora deste ciclo.
_DRAFT_ALLOWED_MODULES = frozenset(
    {
        "ilpis",
        "usuarios",
        "funcionarios",
        "perfis",
        "configuracoes",
        "permissoes",
        "auditoria",
    }
)


def _normalise_situacao(situacao: str | None) -> str:
    return (situacao or "").strip().upper()


def _permission_key_is_usable(permission_key: str, ilpi_situacao: str | None) -> bool:
    """Predicado unico do GATE-2: esta chave vale nesta situacao de ILPI?

    Aplicado em dois pontos — no filtro de `permission_keys` ao montar o contexto
    e em `_permission_is_allowed` — porque existe rota que resolve RBAC lendo
    `context.permission_keys` direto, sem passar por `require_permission`
    (o Prontuario). A regra, porem, mora aqui e so aqui.
    """

    if _normalise_situacao(ilpi_situacao) not in ILPI_SITUACAO_RASCUNHO:
        return True
    modulo, separador, acao = permission_key.partition(":")
    if not separador or not acao:
        # Chave malformada nao vira permissao em rascunho.
        return False
    return modulo in _DRAFT_ALLOWED_MODULES

# These values are the scope metadata of migration 004.  The database model
# intentionally stores the permission key, not this catalog annotation.
_GLOBAL_ONLY_PERMISSIONS = frozenset(
    {
        "ilpis:criar",
        "ilpis:ativar",
        "ilpis:suspender",
        "ilpis:inativar",
    }
)

# #15 (034, D3 = opcao B): escritas clinicas retiradas do ilpi_admin. Mesma lista
# congelada na 034. Ate o prazo da ILPI em `transicao_admin_clinico`, a sessao do
# ilpi_admin ainda as tem (carencia); depois, so leituras, Dashboard e Alertas.
ESCRITAS_CLINICAS_ADMIN = frozenset(
    {
        "avaliacoes:criar", "avaliacoes:atualizar",
        "grau_dependencia:criar",
        "sinais_vitais:criar",
        "intercorrencias:criar", "intercorrencias:atualizar",
        "planos_cuidados:criar", "planos_cuidados:atualizar", "planos_cuidados:revisar",
        "planos_cuidados:aprovar", "planos_cuidados:encerrar",
        "programacoes:criar", "programacoes:atualizar", "programacoes:inativar",
        "ocorrencias:cancelar",
        "execucoes:criar", "execucoes:corrigir",
    }
)
ILPI_ADMIN_KEY = "ilpi_admin"
# #367 (D3/R2): o que nenhum perfil institucional recebe pela tela de perfis e o
# que fica fora do Gestor/Administrador da ILPI. Lista fechada e unica: tudo o
# mais do catalogo e concedivel em escopo ILPI e pertence ao `ilpi_admin`
# (template e clones). `portal_familia:ler` e exclusiva do familiar; `tarefas`
# nao tem rota nem tela (o catalogo guarda as chaves, ninguem as recebe).
PERMISSOES_NAO_CONCEDIVEIS_ILPI = frozenset({"ilpis:criar", "ilpis:ativar", "ilpis:suspender", "ilpis:inativar",
                                             "portal_familia:ler"})
MODULOS_NAO_CONCEDIVEIS_ILPI = frozenset({"tarefas"})


# ---------------------------------------------------------------------------
# E2.0 (pós-QA): matriz perfil x ação. Fonte única do que cada perfil padrão
# NUNCA exerce, mesmo que o banco lhe conceda a chave. Vale na sessão (API e
# `/auth/permissoes`, que o menu lê) e no editor de perfis. Linhas da matriz e
# decisões pendentes: docs do pós-QA, E2.0; cada linha tem teste de API
# (`test_379_matriz_permissoes`).
#
# E2.4 (P11): o Gestor/Administrador não pratica ato clínico nem estorna registro
# clínico. É a exceção à concessão automática da 047 (R2): toda chave de escrita
# destes módulos, inclusive as que surgirem depois, fica de fora. Leituras seguem.
# O Administrativo segue a mesma regra (sem acesso clínico de escrita).
MODULOS_DE_ATO_CLINICO = frozenset({
    "administracoes", "alergias", "avaliacoes", "balanco_hidrico", "execucoes", "grau_dependencia", "intercorrencias",
    "ocorrencias", "planos_cuidados", "prescricoes", "programacoes", "sinais_vitais",
})
PERFIS_SEM_ATO_CLINICO = frozenset({ILPI_ADMIN_KEY, "administrativo"})
# E2.1 (P9, P10): criar, ativar, substituir, suspender e encerrar prescrição é do
# Médico. Sem transcrição de receita externa por enquanto (P9).
PRESCRICAO_ESCRITA = frozenset({"prescricoes:criar", "prescricoes:atualizar", "prescricoes:confirmar_alerta"})
# E2.5 (P12): aplicar a Katz (que origina o grau). Quem aplicava, menos Fisioterapia,
# Nutrição e Gestor: chave derivada, sem linha no catálogo. Vale para quem tem
# `avaliacoes:criar` e não tem a Katz vedada pela matriz (`chaves_derivadas`).
APLICAR_KATZ = "avaliacoes:aplicar_katz"
# E4.5 (P23): registro restrito de violência ou negligência. Só Serviço Social,
# Psicologia e RT exercem as chaves; nenhum outro perfil, nem o Gestor (P23,
# padrão "não vê") nem perfil criado pela ILPI, mesmo que o banco as conceda.
MODULOS_DE_REGISTRO_RESTRITO = frozenset({"registro_violencia"})
PERFIS_DO_REGISTRO_RESTRITO = frozenset({"assistente_social", "psicologo", "responsavel_tecnico"})
# Revalidacao 16/12 (E4.5, menor privilegio): estornar o registro restrito e de
# quem fez o registro e da RT. Os demais perfis que registram (Servico Social,
# Psicologia) leem e registram, mas nao estornam o registro de outra pessoa.
PERFIL_RT = "responsavel_tecnico"


def pode_estornar_registro_restrito(context: "SecurityContext", autor_id: str | None) -> bool:
    return context.perfil.chave == PERFIL_RT or (autor_id is not None and autor_id == context.user.id)
# E5.3 (P26, padrão "criar só esses perfis e RT"): compromisso na Agenda é criado
# por Serviço Social, Fisioterapia, Nutrição, Psicologia e RT. Os demais perfis
# padrão não criam, mesmo que o banco conceda (o Gestor recebe pela guarda R2).
# Perfil criado pela ILPI segue o que ela conceder.
AGENDA_CRIAR = "agenda:criar"
PERFIS_PADRAO_QUE_NAO_AGENDAM = frozenset({ILPI_ADMIN_KEY, "administrativo", "enfermagem", "medico", "cuidador"})
# S6.3 (#465, D7): fechar o balanço hídrico (e estornar o fechamento) é da Enfermagem e do RT.
BALANCO_FECHAR = "balanco_hidrico:fechar"
VEDADAS_POR_PERFIL = {
    "enfermagem": PRESCRICAO_ESCRITA,
    "responsavel_tecnico": PRESCRICAO_ESCRITA,
    "cuidador": PRESCRICAO_ESCRITA | {APLICAR_KATZ, BALANCO_FECHAR},
    "medico": frozenset({BALANCO_FECHAR}),
    "fisioterapeuta": PRESCRICAO_ESCRITA | {APLICAR_KATZ, BALANCO_FECHAR},
    "nutricionista": PRESCRICAO_ESCRITA | {APLICAR_KATZ, BALANCO_FECHAR},
    "psicologo": PRESCRICAO_ESCRITA | {BALANCO_FECHAR},
    "assistente_social": PRESCRICAO_ESCRITA | {APLICAR_KATZ, BALANCO_FECHAR},
}


def ato_clinico(chave: str) -> bool:
    """Escrita (qualquer ação além de `ler`) num módulo clínico ou de evolução."""
    modulo, _, acao = chave.partition(":")
    return acao != "ler" and (modulo in MODULOS_DE_ATO_CLINICO or modulo.startswith("multidisciplinar."))


def chaves_derivadas(perfil_chave: str | None, chaves) -> frozenset[str]:
    """E2.5: chaves que a matriz deriva das concedidas (hoje, só aplicar a Katz)."""
    if "avaliacoes:criar" in chaves and not vedada_ao_perfil(perfil_chave, APLICAR_KATZ):
        return frozenset({APLICAR_KATZ})
    return frozenset()


def vedada_ao_perfil(perfil_chave: str | None, chave: str) -> bool:
    """E2.0: a matriz proíbe esta chave a este perfil padrão?"""
    if chave.partition(":")[0] in MODULOS_DE_REGISTRO_RESTRITO:
        return perfil_chave not in PERFIS_DO_REGISTRO_RESTRITO
    if chave == AGENDA_CRIAR:
        return perfil_chave in PERFIS_PADRAO_QUE_NAO_AGENDAM
    if perfil_chave in PERFIS_SEM_ATO_CLINICO:
        return ato_clinico(chave)
    return chave in VEDADAS_POR_PERFIL.get(perfil_chave or "", frozenset())


def permissao_concedivel_ilpi(chave: str, modulo: str) -> bool:
    """#367: a chave pode estar num perfil institucional editavel?"""
    return ("*" not in chave and chave not in PERMISSOES_NAO_CONCEDIVEIS_ILPI
            and modulo not in MODULOS_NAO_CONCEDIVEIS_ILPI)


def administra_a_ilpi(context: "SecurityContext") -> bool:
    """Excecao nomeada da anti-escalada: o Gestor/Administrador da propria ILPI."""
    return context.perfil.chave == ILPI_ADMIN_KEY and context.perfil.ilpi_id == context.ilpi_id

# 036 (#271): papel do familiar. So enxerga o portal (e o proprio login/senha):
# qualquer outra rota da API recusa a sessao, mesmo que tenha so contexto de ILPI.
PORTAL_FAMILIA_KEY = "familiar_portal"
_PORTAL_ROTAS_PERMITIDAS = ("/api/portal/resumo", "/api/auth/")
_ILPI_ONLY_PERMISSIONS = frozenset(
    {
        # Administrative password reset is an institutional capability.
        # A global profile must never be able to take over the credential
        # of a user that belongs to an ILPI.
        "usuarios:redefinir_senha",
        "funcionarios:ler",
        "funcionarios:criar",
        "funcionarios:atualizar",
        "funcionarios:inativar",
        "funcionarios:vincular_usuario",
        "perfis:criar",
        "perfis:atualizar",
        "perfis:inativar",
        "perfis:atribuir_permissao",
        "configuracoes:ler",
        "configuracoes:atualizar",
        "residentes:ler",
        "residentes:criar",
        "residentes:atualizar",
        "residentes:inativar",
        # N2 (030, #171): saida do residente e estorno.
        "residentes:registrar_saida",
        "residentes:estornar_saida",
        # #439 (S4.2a): ficha de transferencia hospitalar, so no contexto da ILPI.
        "ficha_transferencia:emitir",
        "admissoes:ler",
        "admissoes:criar",
        "admissoes:atualizar",
        "admissoes:avancar",
        "admissoes:reabrir",
        "admissoes:concluir",
        "admissoes:cancelar",
        "familiares:ler",
        "familiares:criar",
        "familiares:atualizar",
        "familiares:inativar",
        "tarefas:ler",
        "tarefas:criar",
        "tarefas:atualizar",
        "tarefas:inativar",
        "sinais_vitais:ler",
        "sinais_vitais:criar",
        "documentos:ler",
        "documentos:criar",
        "documentos:atualizar",
        "documentos:inativar",
        "documentos:validar",
        "quartos_leitos:ler",
        "quartos_leitos:criar",
        "quartos_leitos:atualizar",
        "quartos_leitos:inativar",
        "ausencias:ler",
        "ausencias:criar",
        "ausencias:atualizar",
        "avaliacoes:ler",
        "avaliacoes:criar",
        "avaliacoes:atualizar",
        # 040 (#339): estorno com substituto, so Enfermagem e RT.
        "avaliacoes:corrigir",
        "sinais_vitais:corrigir",
        "grau_dependencia:ler",
        "grau_dependencia:criar",
        "intercorrencias:ler",
        "intercorrencias:criar",
        "intercorrencias:atualizar",
        # 041 (#339, D4): estorno de intercorrencia, so Enfermagem e RT.
        "intercorrencias:corrigir",
        "planos_cuidados:ler",
        "planos_cuidados:criar",
        "planos_cuidados:atualizar",
        "planos_cuidados:revisar",
        "planos_cuidados:aprovar",
        "planos_cuidados:encerrar",
        # 060 (pós-QA E5.2, P24): proposta multidisciplinar; a RT aceita.
        "planos_cuidados:propor",
        "programacoes:ler",
        "programacoes:criar",
        "programacoes:atualizar",
        "programacoes:inativar",
        "ocorrencias:ler",
        "ocorrencias:cancelar",
        "execucoes:ler",
        "execucoes:criar",
        "execucoes:corrigir",
        "plantao:ler",
        # #107: alertas derivados leem fatos clinicos da ILPI da sessao.
        "alertas:ler",
        # #123: estado do alerta (assumir/atender/liberar) na ILPI da sessao.
        "alertas:assumir",
        # #125: passagem de plantao da ILPI da sessao.
        "passagem_plantao:ler",
        "passagem_plantao:registrar",
        # #120: estrutura operacional da ILPI da sessao (areas, turnos, plantao real).
        "escala:ler",
        "escala:gerenciar",
        "plantao:registrar",
        # 046 (#362): dimensionamento (grau agregado x escala) da ILPI da sessao.
        "dimensionamento:ler",
        "dimensionamento:gerenciar",
        # 042 (#344): alergias estruturadas do residente.
        "alergias:ler",
        "alergias:registrar",
        "alergias:inativar",
        "medicamentos:ler",
        "medicamentos:criar",
        "medicamentos:atualizar",
        "prescricoes:ler",
        "prescricoes:criar",
        "prescricoes:atualizar",
        # 043 (#345): confirmar alerta de alergia/duplicidade na ativacao.
        "prescricoes:confirmar_alerta",
        "doses_previstas:ler",
        "administracoes:ler",
        "administracoes:criar",
        "administracoes:corrigir",
        # 036 (#271): portal da familia.
        "portal_familia:ler",
        "portal_familia:publicar",
        # 035: complementares D5.
        "agenda:ler",
        # 061 (pós-QA E5.3, P26): criar compromisso; concluir e cancelar seguem em gerenciar.
        "agenda:criar",
        "agenda:gerenciar",
        "pia:ler",
        "pia:registrar",
        "estoque:ler",
        "estoque:movimentar",
        "financeiro:ler",
        "financeiro:gerenciar",
        "multidisciplinar.fisioterapia:ler",
        "multidisciplinar.fisioterapia:registrar",
        "multidisciplinar.nutricao:ler",
        "multidisciplinar.nutricao:registrar",
        "multidisciplinar.psicologia:ler",
        "multidisciplinar.psicologia:registrar",
        "multidisciplinar.servico_social:ler",
        "multidisciplinar.servico_social:registrar",
        "multidisciplinar.enfermagem:ler",
        "multidisciplinar.enfermagem:registrar",
        # S6.3 (#465): balanço hídrico.
        "balanco_hidrico:ler",
        "balanco_hidrico:registrar",
        "balanco_hidrico:corrigir",
        "balanco_hidrico:fechar",
    }
)
_CLINICAL_MODULES = frozenset(
    {
        "residentes",
        "familiares",
        "documentos",
        "quartos_leitos",
        "admissoes",
        "avaliacoes",
        "grau_dependencia",
        "planos_cuidados",
        "programacoes",
        "ocorrencias",
        "execucoes",
        "plantao",
        "tarefas",
        "cuidados_diarios",
        "alergias",
        "medicamentos",
        "prescricoes",
        "doses_previstas",
        "administracoes",
        "sinais_vitais",
        "intercorrencias",
        "balanco_hidrico",
        "agenda",
        "passagem_plantao",
        "alertas",
        "estoque",
        "financeiro",
        "portal_familia",
        "relatorios",
        "supervisao",
        "compliance",
        "uploads",
        # N6 (#206): ausencia e escala revelam afastamento/saude da equipe.
        "ausencias",
        "escala",
        # 046 (#362): conta residentes por grau de dependencia.
        "dimensionamento",
        # #439: a ficha de transferencia agrega dados clinicos do residente.
        "ficha_transferencia",
        "multidisciplinar",
        "pia",
    }
)


@dataclass(frozen=True, slots=True)
class SecurityContext:
    """A database-verified authorization context for one request."""

    user: User
    perfil: Perfil
    vinculo: UsuarioIlpiPerfil
    scope: str
    ilpi_id: str | None
    permission_keys: frozenset[str] = field(default_factory=frozenset)
    # GATE-2: situacao da ILPI do contexto, lida do banco a cada carga. `None`
    # em contexto global e para quem constroi o contexto direto — e nesse caso
    # nenhuma restricao de rascunho se aplica, porque nao ha instituicao.
    ilpi_situacao: str | None = None
    # #15: escritas clinicas que o ilpi_admin ainda tem por carencia (vazio fora dela).
    carencia_clinica: frozenset[str] = field(default_factory=frozenset)

    @property
    def profile(self) -> Perfil:
        return self.perfil

    @property
    def link(self) -> UsuarioIlpiPerfil:
        return self.vinculo

    @property
    def perfil_id(self) -> str:
        return self.perfil.id

    @property
    def tenant_id(self) -> str | None:
        return self.ilpi_id


@dataclass(frozen=True, slots=True)
class _ContextCandidate:
    perfil: Perfil
    vinculo: UsuarioIlpiPerfil
    scope: str
    ilpi_id: str | None


def _deny(
    *,
    code: str,
    http_status: int,
    message: str,
    context: SecurityContext | None = None,
    user_id: str | None = None,
) -> None:
    """Log only technical identifiers, never request or credential data."""

    resolved_user_id = user_id
    resolved_scope: str | None = None
    resolved_ilpi_id: str | None = None
    resolved_perfil_id: str | None = None
    if context is not None:
        resolved_user_id = context.user.id
        resolved_scope = context.scope
        resolved_ilpi_id = context.ilpi_id
        resolved_perfil_id = context.perfil.id

    logger.warning(
        "authorization_denied code=%s status=%s user_id=%s scope=%s ilpi_id=%s perfil_id=%s",
        code,
        http_status,
        resolved_user_id,
        resolved_scope,
        resolved_ilpi_id,
        resolved_perfil_id,
    )
    raise HTTPException(
        status_code=http_status,
        detail={"code": code, "message": message},
    )


def _is_current_link(vinculo: UsuarioIlpiPerfil) -> bool:
    now = datetime.now(timezone.utc)
    if vinculo.data_inicial is not None:
        start = vinculo.data_inicial
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if start > now:
            return False
    if vinculo.data_final is not None:
        end = vinculo.data_final
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if end <= now:
            return False
    return True


def _candidate_for(
    user_id: str,
    perfil: Perfil,
    vinculo: UsuarioIlpiPerfil,
) -> _ContextCandidate | None:
    if vinculo.usuario_id != user_id:
        return None
    if vinculo.situacao != "ativo" or perfil.situacao != "ativo":
        return None
    if not _is_current_link(vinculo):
        return None

    if perfil.escopo == GLOBAL_SCOPE:
        if (
            perfil.chave != "platform_superuser"
            or perfil.ilpi_id is not None
            or vinculo.ilpi_id is not None
        ):
            return None
        return _ContextCandidate(perfil, vinculo, GLOBAL_SCOPE, None)

    if perfil.escopo == ILPI_SCOPE:
        # A template profile (including ilpi_admin) has no tenant and cannot
        # authorize institutional access by itself.
        if (
            perfil.chave == "platform_superuser"
            or perfil.ilpi_id is None
            or vinculo.ilpi_id is None
            or perfil.ilpi_id != vinculo.ilpi_id
        ):
            return None
        return _ContextCandidate(perfil, vinculo, ILPI_SCOPE, vinculo.ilpi_id)

    return None


def _normalise_selector(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _context_is_valid(context: SecurityContext) -> bool:
    """Validate the invariants again for guards receiving a context object."""

    if not isinstance(context, SecurityContext) or not context.user.ativo:
        return False
    if context.perfil.situacao != "ativo" or context.vinculo.situacao != "ativo":
        return False
    if context.vinculo.usuario_id != context.user.id or not _is_current_link(context.vinculo):
        return False

    if context.scope == GLOBAL_SCOPE:
        return (
            context.ilpi_id is None
            and context.perfil.escopo == GLOBAL_SCOPE
            and context.perfil.chave == "platform_superuser"
            and context.perfil.ilpi_id is None
            and context.vinculo.ilpi_id is None
        )

    return (
        context.scope == ILPI_SCOPE
        and context.ilpi_id is not None
        and context.perfil.escopo == ILPI_SCOPE
        and context.perfil.ilpi_id is not None
        and context.vinculo.ilpi_id == context.perfil.ilpi_id == context.ilpi_id
        and context.perfil.chave != "platform_superuser"
    )


async def _carencia_clinica(db: AsyncSession, candidate, permissions) -> frozenset[str]:
    """#15: escritas clinicas do ilpi_admin ainda dentro do prazo da ILPI.

    So consulta o prazo quando o perfil e ilpi_admin e as escritas ja nao estao
    nos grants (depois da 034); antes dela nada muda.
    """
    if candidate.scope != ILPI_SCOPE or candidate.perfil.chave != ILPI_ADMIN_KEY:
        return frozenset()
    if ESCRITAS_CLINICAS_ADMIN & set(permissions):
        return frozenset()
    # Antes da 034 o template ainda tem as escritas: um clone sem elas foi
    # recortado de proposito e nao ganha carencia (e a tabela de prazos nem existe).
    template_ainda_tem = (
        await db.execute(
            select(PerfilPermissao.perfil_id)
            .join(Perfil, Perfil.id == PerfilPermissao.perfil_id)
            .join(Permissao, Permissao.id == PerfilPermissao.permissao_id)
            .where(
                Perfil.chave == ILPI_ADMIN_KEY,
                Perfil.ilpi_id.is_(None),
                Permissao.chave.in_(ESCRITAS_CLINICAS_ADMIN),
            )
            .limit(1)
        )
    ).first()
    if template_ainda_tem is not None:
        return frozenset()
    # Em revisoes anteriores as escritas nem existem no catalogo (o template nao
    # as tem por outro motivo): so o estado pos-034 tem catalogo sem o vinculo.
    no_catalogo = (
        await db.execute(
            select(Permissao.id).where(Permissao.chave.in_(ESCRITAS_CLINICAS_ADMIN)).limit(1)
        )
    ).first()
    if no_catalogo is None:
        return frozenset()
    prazo = (
        await db.execute(
            select(TransicaoAdminClinico.prazo).where(TransicaoAdminClinico.ilpi_id == candidate.ilpi_id)
        )
    ).scalar_one_or_none()
    if prazo is None:
        return frozenset()
    if prazo.tzinfo is None:
        prazo = prazo.replace(tzinfo=timezone.utc)
    return ESCRITAS_CLINICAS_ADMIN if prazo > datetime.now(timezone.utc) else frozenset()


def _permissao_sintetica(permission_key: str) -> Permissao:
    modulo, _, acao = permission_key.partition(":")
    return Permissao(chave=permission_key, modulo=modulo, acao=acao)


async def load_security_context(
    db: AsyncSession,
    user: User | str,
    *,
    scope: str | None = None,
    ilpi_id: str | None = None,
    perfil_id: str | None = None,
) -> SecurityContext:
    """Load and validate one context from the authenticated user's database row."""

    user_id = user.id if isinstance(user, User) else user
    if not isinstance(user_id, str) or not user_id:
        _deny(
            code=AUTHENTICATION_REQUIRED,
            http_status=status.HTTP_401_UNAUTHORIZED,
            message="Autenticação obrigatória",
            user_id=None,
        )

    user_result = await db.execute(select(User).where(User.id == user_id))
    database_user = user_result.scalar_one_or_none()
    if database_user is None:
        _deny(
            code=AUTHENTICATION_REQUIRED,
            http_status=status.HTTP_401_UNAUTHORIZED,
            message="Autenticação obrigatória",
            user_id=user_id,
        )
    if not database_user.ativo:
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            user_id=database_user.id,
        )

    selected_scope = _normalise_selector(scope)
    selected_ilpi_id = _normalise_selector(ilpi_id)
    selected_perfil_id = _normalise_selector(perfil_id)
    if selected_scope is not None:
        selected_scope = selected_scope.lower()
        if selected_scope not in {GLOBAL_SCOPE, ILPI_SCOPE}:
            _deny(
                code=AUTH_CONTEXT_REQUIRED,
                http_status=status.HTTP_403_FORBIDDEN,
                message="Contexto de autorização não disponível",
                user_id=database_user.id,
            )

    rows = (
        await db.execute(
            select(UsuarioIlpiPerfil, Perfil)
            .join(Perfil, Perfil.id == UsuarioIlpiPerfil.perfil_id)
            .where(UsuarioIlpiPerfil.usuario_id == database_user.id)
        )
    ).all()
    candidates = [
        candidate
        for vinculo, perfil in rows
        if (candidate := _candidate_for(database_user.id, perfil, vinculo)) is not None
    ]

    if selected_scope == GLOBAL_SCOPE and selected_ilpi_id is not None:
        candidates = []
    else:
        if selected_scope is not None:
            candidates = [item for item in candidates if item.scope == selected_scope]
        if selected_ilpi_id is not None:
            candidates = [
                item for item in candidates if item.ilpi_id == selected_ilpi_id
            ]
    if selected_perfil_id is not None:
        candidates = [item for item in candidates if item.perfil.id == selected_perfil_id]

    if len(candidates) == 0:
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            user_id=database_user.id,
        )
    if len(candidates) > 1:
        _deny(
            code=PROFILE_SELECTION_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Selecione um perfil e contexto",
            user_id=database_user.id,
        )

    candidate = candidates[0]
    permissions = (
        await db.execute(
            select(Permissao.chave)
            .join(PerfilPermissao, PerfilPermissao.permissao_id == Permissao.id)
            .where(PerfilPermissao.perfil_id == candidate.perfil.id)
        )
    ).scalars().all()
    # A situacao da ILPI e lida ANTES de montar o contexto porque ela participa
    # do proprio conteudo dele: filtra as permissoes (GATE-2) e decide se o
    # contexto existe (GATE-1). Uma unica consulta serve aos dois.
    ilpi_situacao: str | None = None
    if candidate.scope == ILPI_SCOPE:
        ilpi_situacao = (
            await db.execute(
                select(Instituicao.situacao).where(Instituicao.id == candidate.ilpi_id)
            )
        ).scalar_one_or_none()
    carencia = await _carencia_clinica(db, candidate, permissions)
    usaveis = frozenset(
        key for key in (*permissions, *carencia)
        if _permission_key_is_usable(key, ilpi_situacao) and not vedada_ao_perfil(candidate.perfil.chave, key)
    )

    context = SecurityContext(
        user=database_user,
        perfil=candidate.perfil,
        vinculo=candidate.vinculo,
        scope=candidate.scope,
        ilpi_id=candidate.ilpi_id,
        # GATE-2: o contexto de uma ILPI em rascunho ja nasce sem as permissoes
        # que ela nao pode usar. Isso protege inclusive quem le
        # `context.permission_keys` sem passar por `require_permission`.
        # E2.0: a matriz tira o vedado ao perfil e acrescenta o que deriva (Katz).
        permission_keys=usaveis | chaves_derivadas(candidate.perfil.chave, usaveis),
        ilpi_situacao=ilpi_situacao,
        carencia_clinica=carencia,
    )
    if not _context_is_valid(context):
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            context=context,
        )
    if context.scope == ILPI_SCOPE:
        # GATE-1: a situacao da ILPI e reconsultada a cada requisicao, e nao lida
        # do token, porque `load_security_context` roda em TODA requisicao
        # institucional (via `get_security_context` e via a recarga de
        # `require_permission`). E isso que faz um token emitido ANTES da
        # inativacao parar de valer na proxima requisicao, sem depender de
        # revogar sessao alguma.
        #
        # Denylist proposital: so `INATIVA` bloqueia o contexto. RASCUNHO nao
        # perde o contexto — perde permissoes, acima (GATE-2) — e SUSPENSA segue
        # nao avaliada.
        if _normalise_situacao(ilpi_situacao) == ILPI_SITUACAO_INATIVA:
            _deny(
                code=ILPI_INATIVA,
                http_status=status.HTTP_403_FORBIDDEN,
                message="Instituição inativa",
                context=context,
            )
        # 036 (#271): o familiar do portal nao e funcionario. No lugar do
        # funcionario ativo, exige o vinculo de familiar com o portal liberado;
        # a sessao continua restrita as rotas do portal (get_security_context).
        if context.perfil.chave == PORTAL_FAMILIA_KEY:
            from ..infrastructure.models import Familiar

            liberado = (
                await db.execute(
                    select(Familiar.id).where(
                        Familiar.ilpi_id == context.ilpi_id,
                        Familiar.usuario_id == context.user.id,
                        Familiar.portal_ativo.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if liberado is None:
                _deny(
                    code=AUTH_CONTEXT_REQUIRED,
                    http_status=status.HTTP_403_FORBIDDEN,
                    message="Contexto de autorização não disponível",
                    context=context,
                )
            return context
        active_employee = (
            await db.execute(
                select(Funcionario.id).where(
                    Funcionario.ilpi_id == context.ilpi_id,
                    Funcionario.usuario_id == context.user.id,
                    Funcionario.situacao == "ativo",
                )
            )
        ).scalar_one_or_none()
        if active_employee is None:
            _deny(
                code=AUTH_CONTEXT_REQUIRED,
                http_status=status.HTTP_403_FORBIDDEN,
                message="Contexto de autorização não disponível",
                context=context,
            )
    return context


async def build_security_context(
    user: User | str,
    db: AsyncSession,
    *,
    scope: str | None = None,
    ilpi_id: str | None = None,
    perfil_id: str | None = None,
) -> SecurityContext:
    """Argument-order convenience wrapper for application services/tests."""

    return await load_security_context(
        db,
        user,
        scope=scope,
        ilpi_id=ilpi_id,
        perfil_id=perfil_id,
    )


def _header(request: Request, *names: str) -> str | None:
    for name in names:
        value = _normalise_selector(request.headers.get(name))
        if value is not None:
            return value
    return None


def _token_payload_from_request(request: Request) -> dict | None:
    try:
        found = request_access_token(request)
    except HTTPException:
        return None
    if found is None:
        return None
    return decode_access_token(found[0])


async def get_security_context(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SecurityContext:
    """FastAPI dependency resolving only validated header selectors.

    Body and query-string tenant values are deliberately not read here.  A
    future route may send a profile/tenant selector in these headers, but the
    selector is always checked against the user's database links.
    """
    if current_user.exige_troca_senha:
        _deny(
            code=FIRST_PASSWORD_CHANGE_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Troca de senha obrigatória",
            user_id=current_user.id,
        )

    token_payload = _token_payload_from_request(request)
    token_scope = _normalise_selector(token_payload.get("scope") if token_payload else None)
    token_ilpi_id = _normalise_selector(token_payload.get("ilpi_id") if token_payload else None)
    token_perfil_id = _normalise_selector(token_payload.get("perfil_id") if token_payload else None)
    header_scope = _header(request, "X-Scope", "X-Context-Scope")
    header_ilpi_id = _header(request, "X-ILPI-ID", "X-Instituicao-ID")
    header_perfil_id = _header(request, "X-Perfil-ID", "X-Profile-ID")

    if token_scope is not None:
        for selected, header_value in (
            (token_scope, header_scope),
            (token_ilpi_id, header_ilpi_id),
            (token_perfil_id, header_perfil_id),
        ):
            if header_value is not None and header_value != selected:
                _deny(
                    code=AUTH_CONTEXT_REQUIRED,
                    http_status=status.HTTP_403_FORBIDDEN,
                    message="Contexto de autorização não disponível",
                    user_id=current_user.id,
                )
        scope = token_scope
        ilpi_id = token_ilpi_id
        perfil_id = token_perfil_id
    else:
        scope = header_scope
        ilpi_id = header_ilpi_id
        perfil_id = header_perfil_id

    context = await load_security_context(
        db,
        current_user,
        scope=scope,
        ilpi_id=ilpi_id,
        perfil_id=perfil_id,
    )
    perfil = getattr(context, "perfil", None)
    if getattr(perfil, "chave", None) == PORTAL_FAMILIA_KEY and not request.url.path.startswith(_PORTAL_ROTAS_PERMITIDAS):
        _deny(
            code=PERMISSION_DENIED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Acesso não permitido",
            context=context,
        )
    return context


async def require_global_scope(
    context: SecurityContext = Depends(get_security_context),
) -> SecurityContext:
    if not _context_is_valid(context):
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            context=context if isinstance(context, SecurityContext) else None,
        )
    if context.scope != GLOBAL_SCOPE:
        _deny(
            code=GLOBAL_SCOPE_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Escopo global obrigatório",
            context=context,
        )
    return context


async def require_ilpi_context(
    context: SecurityContext = Depends(get_security_context),
) -> SecurityContext:
    if not _context_is_valid(context):
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            context=context if isinstance(context, SecurityContext) else None,
        )
    if context.scope != ILPI_SCOPE:
        _deny(
            code=ILPI_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto institucional obrigatório",
            context=context,
        )
    return context


def _permission_is_allowed(context: SecurityContext, permission: Permissao) -> bool:
    key = permission.chave
    if "*" in key:
        return False
    # GATE-2: mesmo predicado usado no filtro de `permission_keys`. Aqui ele
    # protege o caminho de `require_permission`, que consulta a permissao no
    # banco em vez de olhar o conjunto ja filtrado.
    if not _permission_key_is_usable(key, context.ilpi_situacao):
        return False
    if vedada_ao_perfil(context.perfil.chave, key):
        return False
    if context.scope == GLOBAL_SCOPE and key in _ILPI_ONLY_PERMISSIONS:
        return False
    if context.scope == ILPI_SCOPE and key in _GLOBAL_ONLY_PERMISSIONS:
        return False
    # The platform profile is intentionally limited to non-clinical catalog
    # permissions even if an unsafe link is inserted later.
    return not (
        context.perfil.chave == "platform_superuser"
        and permission.modulo in _CLINICAL_MODULES
    )


async def registrar_negativa(db: AsyncSession, context: SecurityContext, permissao: str,
                             request: Request | None = None, residente_id: str | None = None,
                             tela: str | None = None, motivo: str | None = None) -> None:
    """E2.0/E2.7: toda negativa de permissão fica na auditoria (e, com ``motivo``, a recusa por regra).

    Usuário, perfil, permissão pedida, tela/rota e residente quando houver. Grava
    numa transação própria antes do 403; falha ao gravar não muda a negativa.
    """
    from .audit import add_audit

    if residente_id is None and request is not None:
        residente_id = request.path_params.get("residente_id") or request.query_params.get("residente_id")
    try:
        add_audit(
            db,
            acao="acesso.negado",
            entidade=permissao.split(":", 1)[0],
            usuario_id=context.user.id,
            ilpi_id=context.ilpi_id,
            valores_posteriores={
                "permissao": permissao,
                "perfil": context.perfil.chave,
                "perfil_nome": context.perfil.nome,
                # E2.8 (#389): negativa na entrada da tela registra a tela, nao a rota da API.
                "rota": tela or (request.url.path if request is not None else None),
                "metodo": "ABRIR_TELA" if tela else (request.method if request is not None else None),
                "residente_id": residente_id,
                # Revalidação 16/12: recusa por regra (segregação, bifurcação), com a mensagem dada.
                **({"motivo": motivo} if motivo else {}),
            },
            request=request,
        )
        await db.commit()
    except Exception:  # pragma: no cover - a negativa vale mesmo sem o registro
        logger.exception("acesso_negado_sem_registro permissao=%s", permissao)
        await db.rollback()


def require_permission(permission_key: str):
    """Create a FastAPI dependency for one exact permission key."""

    async def permission_guard(
        context: SecurityContext = Depends(get_security_context),
        db: AsyncSession = Depends(get_db),
        request: Request = None,
    ) -> SecurityContext:
        if not _context_is_valid(context):
            _deny(
                code=AUTH_CONTEXT_REQUIRED,
                http_status=status.HTTP_403_FORBIDDEN,
                message="Contexto de autorização não disponível",
                context=context if isinstance(context, SecurityContext) else None,
            )

        if not isinstance(permission_key, str) or not permission_key or "*" in permission_key:
            _deny(
                code=PERMISSION_DENIED,
                http_status=status.HTTP_403_FORBIDDEN,
                message="Permissão não autorizada",
                context=context,
            )

        # Re-read the context so an inactivated user/profile/link cannot use a
        # context object created before the change.
        if isinstance(db, AsyncSession):
            context = await load_security_context(
                db,
                context.user.id,
                scope=context.scope,
                ilpi_id=context.ilpi_id,
                perfil_id=context.perfil.id,
            )
            permission = (
                await db.execute(
                    select(Permissao)
                    .join(PerfilPermissao, PerfilPermissao.permissao_id == Permissao.id)
                    .where(
                        PerfilPermissao.perfil_id == context.perfil.id,
                        Permissao.chave == permission_key,
                    )
                )
            ).scalar_one_or_none()
        else:
            permission = None
            if permission_key in context.permission_keys:
                # Direct callers without a session still get exact-key
                # semantics; FastAPI always supplies the database session.
                permission = Permissao(
                    chave=permission_key,
                    modulo=permission_key.split(":", 1)[0],
                    acao=permission_key.split(":", 1)[1]
                    if ":" in permission_key
                    else "",
                )

        if permission is None and permission_key in context.carencia_clinica:
            # #15: carencia do ilpi_admin; os demais filtros continuam valendo.
            permission = _permissao_sintetica(permission_key)
        if permission is None or not _permission_is_allowed(context, permission):
            if isinstance(db, AsyncSession):
                await registrar_negativa(db, context, permission_key, request)
            _deny(
                code=PERMISSION_DENIED,
                http_status=status.HTTP_403_FORBIDDEN,
                message="Permissão não autorizada",
                context=context,
            )
        return context

    permission_guard.__name__ = (
        f"require_permission_{str(permission_key).replace(':', '_')}"
    )
    return permission_guard


async def allowed_permission_keys(db: AsyncSession, context: SecurityContext) -> list[str]:
    """Chaves que `require_permission` aceitaria agora, neste contexto.

    UX-01 (#83): a navegacao so oferece o que o backend aceitaria. Mesmo
    recarregamento do contexto e mesmo predicado do guard, para a lista nunca
    divergir da autorizacao real. Continua sendo so leitura: quem decide cada
    rota e o `require_permission` dela.
    """
    if not _context_is_valid(context):
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            context=context if isinstance(context, SecurityContext) else None,
        )
    context = await load_security_context(
        db,
        context.user.id,
        scope=context.scope,
        ilpi_id=context.ilpi_id,
        perfil_id=context.perfil.id,
    )
    permissions = (
        await db.execute(
            select(Permissao)
            .join(PerfilPermissao, PerfilPermissao.permissao_id == Permissao.id)
            .where(PerfilPermissao.perfil_id == context.perfil.id)
        )
    ).scalars().all()
    permissions = [*permissions, *(_permissao_sintetica(key) for key in context.carencia_clinica)]
    chaves = {permission.chave for permission in permissions if _permission_is_allowed(context, permission)}
    return sorted(chaves | chaves_derivadas(context.perfil.chave, chaves))


async def block_pending_permission_catalog(
    current_user: User = Depends(get_current_user),
) -> None:
    _deny(
        code=PERMISSION_CATALOG_PENDING,
        http_status=status.HTTP_403_FORBIDDEN,
        message="Catálogo de permissões pendente",
        user_id=current_user.id,
    )


def _resource_tenant(resource: Any) -> str | None:
    if resource is None or isinstance(resource, str):
        return resource
    if isinstance(resource, Mapping):
        for attribute in ("ilpi_id", "instituicao_id"):
            value = resource.get(attribute)
            if value is not None:
                return value
        return None
    for attribute in ("ilpi_id", "instituicao_id"):
        if hasattr(resource, attribute):
            value = getattr(resource, attribute)
            if value is not None:
                return value
    return None


def ensure_same_tenant(
    context: SecurityContext,
    resource: Any,
) -> str:
    """Ensure an institutional resource belongs to the session tenant.

    A global context has no tenant and is allowed to compare/access a resource
    from any tenant; the permission guard still applies.  Institutional
    mismatches deliberately look like a missing resource.
    """

    resource_ilpi_id = _resource_tenant(resource)
    if not _context_is_valid(context):
        _deny(
            code=AUTH_CONTEXT_REQUIRED,
            http_status=status.HTTP_403_FORBIDDEN,
            message="Contexto de autorização não disponível",
            context=context if isinstance(context, SecurityContext) else None,
        )
    if context.scope == GLOBAL_SCOPE:
        if resource_ilpi_id is None:
            _deny(
                code=RESOURCE_NOT_FOUND,
                http_status=status.HTTP_404_NOT_FOUND,
                message="Recurso não encontrado",
                context=context,
            )
        return resource_ilpi_id
    if resource_ilpi_id != context.ilpi_id:
        _deny(
            code=RESOURCE_NOT_FOUND,
            http_status=status.HTTP_404_NOT_FOUND,
            message="Recurso não encontrado",
            context=context,
        )
    return resource_ilpi_id


# Public aliases keep the helper name explicit at call sites.
validate_tenant = ensure_same_tenant
require_same_tenant = ensure_same_tenant


__all__ = [
    "AUTHENTICATION_REQUIRED",
    "AUTH_CONTEXT_REQUIRED",
    "GLOBAL_SCOPE",
    "ILPI_SCOPE",
    "GLOBAL_SCOPE_REQUIRED",
    "ILPI_CONTEXT_REQUIRED",
    "PROFILE_SELECTION_REQUIRED",
    "PERMISSION_DENIED",
    "RESOURCE_NOT_FOUND",
    "PERMISSION_CATALOG_PENDING",
    "FIRST_PASSWORD_CHANGE_REQUIRED",
    "SecurityContext",
    "ILPI_INATIVA",
    "load_security_context",
    "build_security_context",
    "get_security_context",
    "require_global_scope",
    "require_ilpi_context",
    "require_permission",
    "block_pending_permission_catalog",
    "ensure_same_tenant",
    "validate_tenant",
    "require_same_tenant",
]
