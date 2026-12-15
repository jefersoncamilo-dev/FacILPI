from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..domain.validators import validate_cnpj
from ..infrastructure import models as m
from ..infrastructure.database import get_db
from . import schemas as s
from .audit import add_audit
from .profissoes import conselho_da_profissao
from .auth import (
    REFRESH_COOKIE_NAME,
    clear_access_cookies,
    set_access_cookies,
    access_session_identity,
    access_session_identity_for_logout,
    check_rate_limit,
    clear_refresh_cookie,
    create_access_token,
    generate_temporary_password,
    get_current_user,
    hash_password_async,
    issue_refresh_token,
    load_refresh_token,
    refresh_token_is_valid,
    revoke_token_family,
    revoke_user_refresh_tokens,
    set_refresh_cookie,
)
from .bootstrap_state import (
    FIRST_PASSWORD_CHANGED,
    ILPI_CREATED,
    ONBOARDING_COMPLETED,
    ONBOARDING_IN_PROGRESS,
    PLATFORM_BOOTSTRAPPED,
    assert_state,
    load_bootstrap_state,
    public_status,
    state_conflict,
    transition_state,
)
from .security import (
    GLOBAL_SCOPE,
    ILPI_INATIVA,
    ILPI_SCOPE,
    SecurityContext,
    administra_a_ilpi,
    allowed_permission_keys,
    get_security_context,
    load_security_context,
    permissao_concedivel_ilpi,
    require_permission,
    vedada_ao_perfil,
)


ILPI_ADMIN_KEY = "ilpi_admin"
PLATFORM_SUPERUSER_KEY = "platform_superuser"
ADMIN_EMAIL = "admin@ilpi.com"
ILPI_ACTIVE = "ATIVA"
ILPI_INACTIVE = "INATIVA"
ILPI_DRAFT = "ILPI_RASCUNHO"

bootstrap_router = APIRouter(prefix="/bootstrap", tags=["bootstrap"])
auth_session_router = APIRouter(prefix="/auth", tags=["auth"])
instituicoes_router = APIRouter(prefix="/instituicoes", tags=["instituicoes"])
onboarding_router = APIRouter(prefix="/onboarding", tags=["onboarding"])
usuarios_router = APIRouter(prefix="/usuarios", tags=["usuarios"])
funcionarios_router = APIRouter(prefix="/funcionarios", tags=["funcionarios"])
perfis_router = APIRouter(prefix="/perfis", tags=["perfis"])
permissoes_router = APIRouter(prefix="/permissoes", tags=["permissoes"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return str(uuid.uuid4())


def _trim_strings(data: dict) -> dict:
    return {
        key: value.strip() if isinstance(value, str) else value
        for key, value in data.items()
    }


def _public_user(user: m.User) -> dict:
    return {
        "id": user.id,
        "nome": user.nome,
        "email": user.email,
        "ativo": user.ativo,
        "is_superuser": user.is_superuser,
        "exige_troca_senha": user.exige_troca_senha,
    }


def _public_funcionario(employee: m.Funcionario, *, senha_temporaria: str | None = None) -> dict:
    return {
        "id": employee.id,
        "ilpi_id": employee.ilpi_id,
        "usuario_id": employee.usuario_id,
        "nome": employee.nome,
        "cpf": employee.cpf,
        "telefone": employee.telefone,
        "email": employee.email,
        "cargo": employee.cargo,
        "profissao": employee.profissao,
        "conselho_profissional": employee.conselho_profissional,
        "numero_conselho": employee.numero_conselho,
        "uf_conselho": employee.uf_conselho,
        "situacao": employee.situacao,
        "senha_temporaria": senha_temporaria,
    }


def _registration_snapshot(employee: m.Funcionario) -> dict:
    return {
        "nome": employee.nome,
        "cpf": employee.cpf,
        "email": employee.email,
        "telefone": employee.telefone,
        "cargo": employee.cargo,
        "profissao": employee.profissao,
        "conselho_profissional": employee.conselho_profissional,
        "numero_conselho": employee.numero_conselho,
        "uf_conselho": employee.uf_conselho,
        "situacao": employee.situacao,
        "usuario_id": employee.usuario_id,
    }


def _validate_professional_registration(data: dict) -> None:
    """#385 (E2.6, D4): a profissao decide o conselho exigido (profissoes.py).

    Profissao regulamentada sem conselho informado recebe o conselho dela; com
    conselho diferente, recusa. Numero e UF sao obrigatorios. Conselho informado
    para profissao nao regulamentada continua exigindo os tres campos juntos.
    """
    exigido = conselho_da_profissao(data.get("profissao"))
    if exigido:
        informado = (data.get("conselho_profissional") or "").strip()
        if not informado:
            data["conselho_profissional"] = exigido
        elif informado.upper() != exigido.upper():
            raise _http_error(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "CONSELHO_DIFERENTE_DA_PROFISSAO",
                f"Para {data.get('profissao')} o conselho é {exigido}.",
            )
        else:
            data["conselho_profissional"] = exigido
    elif not any(data.get(field) for field in ("conselho_profissional", "numero_conselho", "uf_conselho")):
        return
    missing = [
        field
        for field in ("conselho_profissional", "numero_conselho", "uf_conselho")
        if not data.get(field)
    ]
    if missing:
        conselho = data.get("conselho_profissional") or "conselho"
        raise _http_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "CONSELHO_PROFISSIONAL_REQUIRED",
            f"Informe o número e a UF do {conselho}." if exigido
            else "Conselho profissional, número e UF são obrigatórios juntos.",
        )


async def _revoke_context_refresh_tokens(db: AsyncSession, user_id: str, ilpi_id: str | None) -> int:
    rows = (
        await db.execute(
            select(m.RefreshToken).where(
                m.RefreshToken.user_id == user_id,
                m.RefreshToken.ilpi_id == ilpi_id,
                m.RefreshToken.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    now = _now()
    for row in rows:
        row.revoked_at = now
    return len(rows)


async def _load_local_user(db: AsyncSession, context: SecurityContext, user_id: str) -> m.User:
    result = await db.execute(
        select(m.User)
        .join(m.UsuarioIlpiPerfil, m.UsuarioIlpiPerfil.usuario_id == m.User.id)
        .where(
            m.User.id == user_id,
            m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id,
            m.UsuarioIlpiPerfil.situacao == "ativo",
        )
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND", "Usuário não encontrado")
    return user


def _temporary_password() -> str:
    # Garante senha forte mesmo se token_urlsafe não trouxer todas as classes.
    return f"Aa1!{generate_temporary_password()}"


def _normalise_email(email: str) -> str:
    return email.lower().strip()


def _http_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _require_ilpi_context(context: SecurityContext) -> None:
    if context.scope != ILPI_SCOPE or context.ilpi_id is None:
        raise _http_error(status.HTTP_403_FORBIDDEN, "ILPI_CONTEXT_REQUIRED", "Contexto institucional obrigatório")


def _require_global_context(context: SecurityContext) -> None:
    if context.scope != GLOBAL_SCOPE:
        raise _http_error(status.HTTP_403_FORBIDDEN, "GLOBAL_SCOPE_REQUIRED", "Escopo global obrigatório")


def _ensure_valid_uf(uf: str | None) -> str:
    if uf is None or not uf.strip():
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "UF_REQUIRED", "UF obrigatória para ativar ILPI")
    value = uf.strip().upper()
    if value not in s.UF_VALIDAS:
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "UF_INVALIDA", "UF inválida")
    return value


def _detail_code(exc: HTTPException) -> str | None:
    detail = exc.detail
    return detail.get("code") if isinstance(detail, dict) else None


async def resolve_token_context(
    db: AsyncSession,
    user: m.User,
    *,
    scope: str | None = None,
    ilpi_id: str | None = None,
    perfil_id: str | None = None,
) -> dict[str, str | None]:
    if scope or ilpi_id or perfil_id:
        context = await load_security_context(
            db,
            user,
            scope=scope,
            ilpi_id=ilpi_id,
            perfil_id=perfil_id,
        )
        return {"scope": context.scope, "ilpi_id": context.ilpi_id, "perfil_id": context.perfil.id}

    if user.exige_troca_senha and not user.is_superuser:
        return {"scope": None, "ilpi_id": None, "perfil_id": None}

    if user.is_superuser:
        try:
            context = await load_security_context(db, user, scope=GLOBAL_SCOPE)
            return {"scope": context.scope, "ilpi_id": context.ilpi_id, "perfil_id": context.perfil.id}
        except HTTPException:
            if user.exige_troca_senha:
                return {"scope": None, "ilpi_id": None, "perfil_id": None}
            raise

    try:
        context = await load_security_context(db, user)
    except HTTPException as exc:
        # GATE-1: identidade nao e autorizacao. O usuario de uma ILPI inativa
        # continua autenticando e trocando a senha; o que ele perde e o contexto
        # institucional — e o token sai sem `scope`/`ilpi_id`, de modo que toda
        # rota institucional responde 403.
        #
        # Somente ILPI_INATIVA degrada. Qualquer outra negativa (vinculo ausente,
        # perfil inativo, selecao de perfil necessaria) segue propagando como
        # antes: alargar isso transformaria falhas de autorizacao em logins
        # silenciosamente vazios.
        if _detail_code(exc) != ILPI_INATIVA:
            raise
        return {"scope": None, "ilpi_id": None, "perfil_id": None}
    return {"scope": context.scope, "ilpi_id": context.ilpi_id, "perfil_id": context.perfil.id}


async def issue_session_response(
    db: AsyncSession,
    user: m.User,
    response: Response,
    request: Request,
    *,
    scope: str | None = None,
    ilpi_id: str | None = None,
    perfil_id: str | None = None,
    audit_acao: str | None = None,
) -> dict:
    context = await resolve_token_context(
        db,
        user,
        scope=scope,
        ilpi_id=ilpi_id,
        perfil_id=perfil_id,
    )
    # Uma familia por login/contexto. O mesmo identificador ancora refresh e
    # access token, permitindo revogacao imediata sem nova tabela/migration.
    session_family = _new_id()
    refresh = await issue_refresh_token(
        db,
        user,
        request=request,
        token_family=session_family,
        **context,
    )
    access = create_access_token(user, sid=session_family, **context)
    set_refresh_cookie(response, refresh)
    set_access_cookies(response, access)
    if audit_acao:
        # N3: o contexto auditado e o resolvido no servidor, nunca o pedido.
        # Senha e tokens nao entram; a familia identifica a sessao sem segredo.
        add_audit(
            db,
            acao=audit_acao,
            entidade="users",
            registro_id=user.id,
            usuario_id=user.id,
            ilpi_id=context["ilpi_id"],
            valores_posteriores={
                "scope": context["scope"],
                "perfil_id": context["perfil_id"],
                "sessao": session_family,
            },
            request=request,
        )
    return {
        "access_token": access,
        "token_type": "bearer",
        "exige_troca_senha": user.exige_troca_senha,
    }


@bootstrap_router.get("/status")
async def get_bootstrap_status(db: AsyncSession = Depends(get_db)):
    state = await load_bootstrap_state(db)
    return public_status(state)


@auth_session_router.put("/primeiro-acesso", response_model=s.TokenResponse)
async def primeiro_acesso(
    payload: s.PrimeiroAcessoUpdate,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: m.User = Depends(get_current_user),
):
    check_rate_limit(f"primeiro-acesso:{current_user.id}")
    if payload.nova_senha != payload.confirmar:
        raise _http_error(status.HTTP_400_BAD_REQUEST, "PASSWORD_MISMATCH", "Senhas não conferem")
    if not current_user.exige_troca_senha:
        raise state_conflict("Primeiro acesso já concluído")

    try:
        state = await load_bootstrap_state(db, for_update=True)
        assert_state(state, PLATFORM_BOOTSTRAPPED)
        current_user.password_hash = await hash_password_async(payload.nova_senha)
        current_user.exige_troca_senha = False
        transition_state(
            db,
            state,
            FIRST_PASSWORD_CHANGED,
            usuario_id=current_user.id,
            request=request,
        )
        add_audit(
            db,
            acao="auth.primeiro_acesso",
            entidade="users",
            registro_id=current_user.id,
            usuario_id=current_user.id,
            valores_posteriores={"exige_troca_senha": False},
            request=request,
        )
        await revoke_user_refresh_tokens(db, current_user.id)
        session_payload = await issue_session_response(db, current_user, response, request)
        await db.commit()
        return session_payload
    except HTTPException:
        await db.rollback()
        raise


@auth_session_router.post("/refresh", response_model=s.TokenResponse)
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    row = await load_refresh_token(db, raw_refresh or "")
    # SAFE2-B/M01: um refresh JÁ revogado voltando é evidência de posse indevida —
    # a rotação normal nunca reapresenta o anterior. Antes, isto só recebia 401 e
    # o sinal era descartado: quem roubasse o token e o usasse primeiro ficava com
    # a cadeia ativa e o dono era expulso na renovação seguinte. Agora a família
    # inteira cai, inclusive o token ativo que pode estar com o invasor.
    #
    # O gatilho é só revoked_at: token apenas EXPIRADO não é evidência de roubo e
    # segue no 401 simples abaixo, sem derrubar a sessão.
    if row is not None and row.revoked_at is not None:
        await revoke_token_family(db, row.user_id, row.token_family)
        add_audit(
            db,
            acao="auth.refresh_replay",
            entidade="refresh_tokens",
            registro_id=row.id,
            usuario_id=row.user_id,
            request=request,
        )
        await db.commit()
        clear_refresh_cookie(response)
        # Resposta idêntica à de token inválido: quem replica não descobre que
        # disparou a detecção, nem que a família existia.
        raise _http_error(status.HTTP_401_UNAUTHORIZED, "AUTHENTICATION_REQUIRED", "Autenticação obrigatória")
    if not refresh_token_is_valid(row):
        clear_refresh_cookie(response)
        raise _http_error(status.HTTP_401_UNAUTHORIZED, "AUTHENTICATION_REQUIRED", "Autenticação obrigatória")

    user = (await db.execute(select(m.User).where(m.User.id == row.user_id))).scalar_one_or_none()
    if user is None or not user.ativo:
        row.revoked_at = _now()
        await db.commit()
        clear_refresh_cookie(response)
        raise _http_error(status.HTTP_401_UNAUTHORIZED, "AUTHENTICATION_REQUIRED", "Autenticação obrigatória")

    refresh = await issue_refresh_token(
        db,
        user,
        scope=row.ilpi_id and ILPI_SCOPE or (GLOBAL_SCOPE if row.perfil_id and row.ilpi_id is None else None),
        ilpi_id=row.ilpi_id,
        perfil_id=row.perfil_id,
        request=request,
        token_family=row.token_family,
        replaces=row,
    )
    access = create_access_token(
        user,
        scope=row.ilpi_id and ILPI_SCOPE or (GLOBAL_SCOPE if row.perfil_id and row.ilpi_id is None else None),
        ilpi_id=row.ilpi_id,
        perfil_id=row.perfil_id,
        sid=row.token_family,
    )
    await db.commit()
    set_refresh_cookie(response, refresh)
    set_access_cookies(response, access)
    return {
        "access_token": access,
        "token_type": "bearer",
        "exige_troca_senha": user.exige_troca_senha,
    }


@auth_session_router.post("/logout")
async def logout_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    # Cookie e Bearer podem identificar familias diferentes. Nunca escolhemos
    # uma prova silenciosamente: na divergencia, cada prova revoga exatamente a
    # familia que nomeia e o evento fica registrado em auditoria.
    access_identity = access_session_identity_for_logout(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    row = await load_refresh_token(db, raw_refresh or "")
    cookie_identity = (row.user_id, row.token_family) if row is not None else None

    if access_identity is not None and cookie_identity is not None and access_identity != cookie_identity:
        # Divergencia e tratada explicitamente: cada prova revoga exatamente a
        # familia que nomeia. Nao escolhemos uma como "mais verdadeira", e a
        # resposta continua identica para nao criar um oraculo de sessao.
        revoked_access = await revoke_token_family(db, access_identity[0], access_identity[1])
        revoked_cookie = await revoke_token_family(db, cookie_identity[0], cookie_identity[1])
        if revoked_access or revoked_cookie:
            add_audit(
                db,
                acao="auth.logout_session_mismatch",
                entidade="refresh_tokens",
                registro_id=row.id,
                usuario_id=row.user_id,
                valores_posteriores={
                    "familias_revogadas": int(bool(revoked_access)) + int(bool(revoked_cookie)),
                    "usuarios_divergentes": access_identity[0] != cookie_identity[0],
                },
                request=request,
            )
            await db.commit()
        clear_refresh_cookie(response)
        clear_access_cookies(response)
        return {"mensagem": "Sessão encerrada"}

    target_identity = access_identity or cookie_identity
    if target_identity is not None:
        user_id, token_family = target_identity
        revoked = await revoke_token_family(db, user_id, token_family)
        if revoked:
            add_audit(
                db,
                acao="auth.logout",
                entidade="refresh_tokens",
                registro_id=row.id if row is not None and cookie_identity == target_identity else None,
                usuario_id=user_id,
                valores_posteriores={"familia_revogada": True},
                request=request,
            )
            await db.commit()

    clear_refresh_cookie(response)
    clear_access_cookies(response)
    return {"mensagem": "Sessão encerrada"}


@auth_session_router.get("/permissoes", response_model=s.PermissoesSessaoResponse)
async def permissoes_da_sessao(
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(get_security_context),
):
    """Permissoes efetivas do contexto da sessao (UX-01 / #83), so leitura.

    O contexto vem do token validado, nunca de parametro do cliente. Serve para
    a navegacao nao oferecer o que o backend recusaria; nao autoriza nada.

    Os nomes sao so os do proprio contexto: quem nao tem `ilpis:ler` tambem
    precisa saber em qual instituicao esta operando.
    """
    permissoes = await allowed_permission_keys(db, context)
    ilpi_nome = None
    if context.ilpi_id is not None:
        ilpi = (
            await db.execute(select(m.Instituicao).where(m.Instituicao.id == context.ilpi_id))
        ).scalar_one_or_none()
        if ilpi is not None:
            ilpi_nome = (ilpi.nome_fantasia or "").strip() or ilpi.razao_social
    return {
        "scope": context.scope,
        "ilpi_id": context.ilpi_id,
        "ilpi_nome": ilpi_nome,
        "perfil_nome": context.perfil.nome,
        "permissoes": permissoes,
    }


@auth_session_router.post("/contexto", response_model=s.TokenResponse)
async def selecionar_contexto(
    payload: s.ContextSelection,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: m.User = Depends(get_current_user),
):
    if current_user.exige_troca_senha:
        raise _http_error(status.HTTP_403_FORBIDDEN, "FIRST_PASSWORD_CHANGE_REQUIRED", "Troca de senha obrigatória")

    access_identity = access_session_identity(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    refresh_row = await load_refresh_token(db, raw_refresh or "")
    cookie_identity = (
        (refresh_row.user_id, refresh_row.token_family)
        if refresh_row is not None
        else None
    )
    if (
        access_identity is not None
        and cookie_identity is not None
        and access_identity != cookie_identity
    ):
        raise _http_error(
            status.HTTP_409_CONFLICT,
            "SESSION_MISMATCH",
            "Sessão inconsistente; autentique-se novamente",
        )

    # Troca de contexto e troca de sessao: a familia anterior cai na mesma
    # transacao em que a nova e criada. Falha posterior faz rollback de ambas.
    if access_identity is not None:
        if access_identity[0] != current_user.id:
            raise _http_error(
                status.HTTP_401_UNAUTHORIZED,
                "AUTHENTICATION_REQUIRED",
                "Autenticação obrigatória",
            )
        await revoke_token_family(db, current_user.id, access_identity[1])

    session_payload = await issue_session_response(
        db,
        current_user,
        response,
        request,
        scope=payload.scope,
        ilpi_id=payload.ilpi_id,
        perfil_id=payload.perfil_id,
        audit_acao="auth.contexto_selecionado",
    )
    await db.commit()
    return session_payload


@instituicoes_router.get("/", response_model=list[s.InstituicaoResponse])
async def list_instituicoes(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:ler")),
):
    query = select(m.Instituicao)
    if context.scope == ILPI_SCOPE:
        query = query.where(m.Instituicao.id == context.ilpi_id)
    result = await db.execute(query.order_by(m.Instituicao.created_at.desc()).offset(skip).limit(limit))
    return result.scalars().all()


@instituicoes_router.post("/", response_model=s.InstituicaoResponse, status_code=201)
async def create_instituicao(
    payload: s.InstituicaoCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:criar")),
):
    _require_global_context(context)
    data = _trim_strings(payload.model_dump(exclude_unset=True))
    if data.get("capacidade") is None or data.get("capacidade") <= 0:
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CAPACIDADE_REQUIRED", "Capacidade deve ser maior que zero")
    data["situacao"] = ILPI_DRAFT
    obj = m.Instituicao(**data)
    try:
        state = await load_bootstrap_state(db, for_update=True)
        assert_state(state, FIRST_PASSWORD_CHANGED)
        db.add(obj)
        await db.flush()
        await provisionar_perfis_padrao(db, obj.id, request, context.user.id)
        add_audit(
            db,
            acao="ilpi.criada",
            entidade="instituicoes",
            registro_id=obj.id,
            usuario_id=context.user.id,
            ilpi_id=obj.id,
            valores_posteriores={
                "razao_social": obj.razao_social,
                "finalidade": obj.finalidade,
                "situacao": obj.situacao,
                "capacidade": obj.capacidade,
                "uf": obj.uf,
            },
            request=request,
        )
        transition_state(
            db,
            state,
            ILPI_CREATED,
            usuario_id=context.user.id,
            request=request,
            detalhes={"ilpi_id": obj.id},
        )
        await db.commit()
        await db.refresh(obj)
        return obj
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "ILPI_DUPLICADA", "ILPI já cadastrada")
    except HTTPException:
        await db.rollback()
        raise


@instituicoes_router.get("/{item_id}", response_model=s.InstituicaoResponse)
async def get_instituicao(
    item_id: str,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:ler")),
):
    if context.scope == ILPI_SCOPE and item_id != context.ilpi_id:
        raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
    obj = (await db.execute(select(m.Instituicao).where(m.Instituicao.id == item_id))).scalar_one_or_none()
    if obj is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
    return obj


@instituicoes_router.put("/{item_id}", response_model=s.InstituicaoResponse)
async def update_instituicao(
    item_id: str,
    payload: s.InstituicaoUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:atualizar")),
):
    if context.scope == ILPI_SCOPE and item_id != context.ilpi_id:
        raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
    obj = (await db.execute(select(m.Instituicao).where(m.Instituicao.id == item_id))).scalar_one_or_none()
    if obj is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
    before = {"razao_social": obj.razao_social, "situacao": obj.situacao, "cnpj": obj.cnpj, "uf": obj.uf}
    data = _trim_strings(payload.model_dump(exclude_unset=True))
    data.pop("situacao", None)
    for key, value in data.items():
        setattr(obj, key, value)
    add_audit(
        db,
        acao="ilpi.atualizada",
        entidade="instituicoes",
        registro_id=obj.id,
        usuario_id=context.user.id,
        ilpi_id=obj.id,
        valores_anteriores=before,
        valores_posteriores=data,
        request=request,
    )
    try:
        await db.commit()
        await db.refresh(obj)
        return obj
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "ILPI_DUPLICADA", "ILPI já cadastrada")


async def _activation_admin_exists(db: AsyncSession, ilpi_id: str) -> bool:
    result = await db.execute(
        select(func.count())
        .select_from(m.UsuarioIlpiPerfil)
        .join(m.User, m.User.id == m.UsuarioIlpiPerfil.usuario_id)
        .join(m.Perfil, m.Perfil.id == m.UsuarioIlpiPerfil.perfil_id)
        .join(m.Funcionario, m.Funcionario.usuario_id == m.User.id)
        .where(
            m.UsuarioIlpiPerfil.ilpi_id == ilpi_id,
            m.UsuarioIlpiPerfil.situacao == "ativo",
            m.User.ativo.is_(True),
            m.Perfil.ilpi_id == ilpi_id,
            m.Perfil.chave == ILPI_ADMIN_KEY,
            m.Perfil.escopo == ILPI_SCOPE,
            m.Perfil.situacao == "ativo",
            m.Funcionario.ilpi_id == ilpi_id,
            m.Funcionario.situacao == "ativo",
        )
    )
    return result.scalar_one() > 0


def _validate_activation_fields(obj: m.Instituicao) -> None:
    if not obj.cnpj:
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CNPJ_REQUIRED", "CNPJ obrigatório para ativar ILPI")
    if not validate_cnpj(obj.cnpj):
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CNPJ_INVALIDO", "CNPJ inválido")
    if obj.capacidade is None or obj.capacidade <= 0:
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CAPACIDADE_INVALIDA", "Capacidade deve ser maior que zero")
    obj.uf = _ensure_valid_uf(obj.uf)


@instituicoes_router.post("/{item_id}/ativar", response_model=s.InstituicaoResponse)
async def ativar_instituicao(
    item_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:ativar")),
):
    _require_global_context(context)
    try:
        state = await load_bootstrap_state(db, for_update=True)
        assert_state(state, ONBOARDING_IN_PROGRESS)
        obj = (await db.execute(select(m.Instituicao).where(m.Instituicao.id == item_id))).scalar_one_or_none()
        if obj is None:
            raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
        _validate_activation_fields(obj)
        if not await _activation_admin_exists(db, obj.id):
            raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "ONBOARDING_PENDENTE", "Administrador institucional obrigatório")
        before = {"situacao": obj.situacao}
        obj.situacao = ILPI_ACTIVE
        add_audit(
            db,
            acao="ilpi.ativada",
            entidade="instituicoes",
            registro_id=obj.id,
            usuario_id=context.user.id,
            ilpi_id=obj.id,
            valores_anteriores=before,
            valores_posteriores={"situacao": obj.situacao},
            request=request,
        )
        transition_state(
            db,
            state,
            ONBOARDING_COMPLETED,
            usuario_id=context.user.id,
            request=request,
            detalhes={"ilpi_id": obj.id},
        )
        await db.commit()
        await db.refresh(obj)
        return obj
    except HTTPException:
        await db.rollback()
        raise


@instituicoes_router.delete("/{item_id}", status_code=204)
async def delete_instituicao_logico(
    item_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:inativar")),
):
    obj = (await db.execute(select(m.Instituicao).where(m.Instituicao.id == item_id))).scalar_one_or_none()
    if obj is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
    before = {"situacao": obj.situacao}
    obj.situacao = ILPI_INACTIVE
    add_audit(
        db,
        acao="ilpi.inativada",
        entidade="instituicoes",
        registro_id=obj.id,
        usuario_id=context.user.id,
        ilpi_id=obj.id,
        valores_anteriores=before,
        valores_posteriores={"situacao": obj.situacao},
        request=request,
    )
    await db.commit()
    return None


# #367 (D1): perfis padrao de toda ILPI, clonados dos templates globais na
# criacao. `familiar_portal` fica de fora: e papel do portal da familia e segue
# clonado na primeira liberacao (portal_familia.py).
PERFIS_PADRAO_ILPI = (
    ILPI_ADMIN_KEY, "administrativo", "cuidador", "enfermagem", "medico", "responsavel_tecnico",
    "fisioterapeuta", "nutricionista", "psicologo", "assistente_social",
)


async def _clonar_template(
    db: AsyncSession, chave: str, ilpi_id: str, request: Request | None, user_id: str | None
) -> m.Perfil | None:
    """Clone local do template `chave` para a ILPI; idempotente (devolve o existente)."""
    existing = (
        await db.execute(select(m.Perfil).where(m.Perfil.chave == chave, m.Perfil.ilpi_id == ilpi_id))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    template = (
        await db.execute(
            select(m.Perfil).where(
                m.Perfil.chave == chave, m.Perfil.ilpi_id.is_(None),
                m.Perfil.escopo == ILPI_SCOPE, m.Perfil.situacao == "ativo",
            )
        )
    ).scalar_one_or_none()
    if template is None:
        return None
    profile = m.Perfil(
        id=_new_id(),
        ilpi_id=ilpi_id,
        nome=template.nome,
        chave=template.chave,
        descricao=template.descricao,
        escopo=ILPI_SCOPE,
        situacao="ativo",
    )
    db.add(profile)
    await db.flush()
    permission_ids = (
        await db.execute(
            select(m.PerfilPermissao.permissao_id).where(m.PerfilPermissao.perfil_id == template.id)
        )
    ).scalars().all()
    for permission_id in permission_ids:
        db.add(m.PerfilPermissao(perfil_id=profile.id, permissao_id=permission_id))
    await db.flush()
    add_audit(
        db,
        acao="perfil.clonado",
        entidade="perfis",
        registro_id=profile.id,
        usuario_id=user_id,
        ilpi_id=ilpi_id,
        valores_posteriores={"chave": profile.chave, "template_id": template.id, "permissoes": len(permission_ids)},
        request=request,
    )
    return profile


async def provisionar_perfis_padrao(
    db: AsyncSession, ilpi_id: str, request: Request | None, user_id: str | None
) -> None:
    """#367 (D1): a ILPI nasce com todos os perfis padrao prontos para editar."""
    for chave in PERFIS_PADRAO_ILPI:
        await _clonar_template(db, chave, ilpi_id, request, user_id)


async def _clone_ilpi_admin_profile(db: AsyncSession, ilpi_id: str, request: Request, user_id: str) -> m.Perfil:
    profile = await _clonar_template(db, ILPI_ADMIN_KEY, ilpi_id, request, user_id)
    if profile is None:
        raise RuntimeError("template ilpi_admin ausente: execute as migrations")
    return profile


async def _create_current_user_as_admin(
    db: AsyncSession,
    *,
    ilpi: m.Instituicao,
    current_user: m.User,
    request: Request,
) -> None:
    profile = await _clone_ilpi_admin_profile(db, ilpi.id, request, current_user.id)
    employee = (
        await db.execute(
            select(m.Funcionario).where(
                m.Funcionario.ilpi_id == ilpi.id,
                m.Funcionario.usuario_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if employee is None:
        employee = m.Funcionario(
            id=_new_id(),
            ilpi_id=ilpi.id,
            usuario_id=current_user.id,
            nome=current_user.nome,
            email=current_user.email,
            cargo="Administrador da ILPI",
            situacao="ativo",
        )
        db.add(employee)
        await db.flush()
        add_audit(
            db,
            acao="funcionario.criado",
            entidade="funcionarios",
            registro_id=employee.id,
            usuario_id=current_user.id,
            ilpi_id=ilpi.id,
            valores_posteriores={"nome": employee.nome, "email": employee.email, "cargo": employee.cargo},
            request=request,
        )

    link = (
        await db.execute(
            select(m.UsuarioIlpiPerfil).where(
                m.UsuarioIlpiPerfil.usuario_id == current_user.id,
                m.UsuarioIlpiPerfil.ilpi_id == ilpi.id,
                m.UsuarioIlpiPerfil.perfil_id == profile.id,
            )
        )
    ).scalar_one_or_none()
    if link is None:
        link = m.UsuarioIlpiPerfil(
            id=_new_id(),
            usuario_id=current_user.id,
            ilpi_id=ilpi.id,
            perfil_id=profile.id,
            situacao="ativo",
        )
        db.add(link)
        await db.flush()
        add_audit(
            db,
            acao="usuario_ilpi_perfil.criado",
            entidade="usuario_ilpi_perfis",
            registro_id=link.id,
            usuario_id=current_user.id,
            ilpi_id=ilpi.id,
            valores_posteriores={"usuario_id": current_user.id, "perfil_id": profile.id, "ilpi_id": ilpi.id},
            request=request,
        )


async def _load_ilpi_for_onboarding(db: AsyncSession, ilpi_id: str) -> m.Instituicao:
    ilpi = (await db.execute(select(m.Instituicao).where(m.Instituicao.id == ilpi_id))).scalar_one_or_none()
    if ilpi is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Recurso não encontrado")
    return ilpi


@onboarding_router.post("/{ilpi_id}/iniciar")
async def iniciar_onboarding(
    ilpi_id: str,
    payload: s.OnboardingStart,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:atualizar")),
):
    _require_global_context(context)
    try:
        state = await load_bootstrap_state(db, for_update=True)
        assert_state(state, ILPI_CREATED)
        ilpi = await _load_ilpi_for_onboarding(db, ilpi_id)
        if payload.usar_usuario_atual_como_admin:
            await _create_current_user_as_admin(db, ilpi=ilpi, current_user=context.user, request=request)
        add_audit(
            db,
            acao="onboarding.iniciado",
            entidade="instituicoes",
            registro_id=ilpi.id,
            usuario_id=context.user.id,
            ilpi_id=ilpi.id,
            valores_posteriores={"usar_usuario_atual_como_admin": payload.usar_usuario_atual_como_admin},
            request=request,
        )
        transition_state(
            db,
            state,
            ONBOARDING_IN_PROGRESS,
            usuario_id=context.user.id,
            request=request,
            detalhes={"ilpi_id": ilpi.id},
        )
        await db.commit()
        return {"estado": ONBOARDING_IN_PROGRESS, "ilpi_id": ilpi.id}
    except HTTPException:
        await db.rollback()
        raise


@onboarding_router.post("/{ilpi_id}/admin-atual")
async def criar_admin_atual_onboarding(
    ilpi_id: str,
    payload: s.OnboardingStart,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("ilpis:atualizar")),
):
    _require_global_context(context)
    if not payload.usar_usuario_atual_como_admin:
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CONFIRMACAO_REQUIRED", "Confirmação explícita obrigatória")
    try:
        state = await load_bootstrap_state(db, for_update=True)
        assert_state(state, ONBOARDING_IN_PROGRESS)
        ilpi = await _load_ilpi_for_onboarding(db, ilpi_id)
        await _create_current_user_as_admin(db, ilpi=ilpi, current_user=context.user, request=request)
        add_audit(
            db,
            acao="onboarding.admin_atual_criado",
            entidade="instituicoes",
            registro_id=ilpi.id,
            usuario_id=context.user.id,
            ilpi_id=ilpi.id,
            request=request,
        )
        await db.commit()
        return {"estado": state.estado, "ilpi_id": ilpi.id}
    except HTTPException:
        await db.rollback()
        raise


@usuarios_router.post("/", response_model=s.UsuarioAdminResponse, status_code=201)
async def criar_usuario(
    payload: s.UsuarioAdminCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:criar")),
):
    _require_ilpi_context(context)
    temp_password = _temporary_password()
    user = m.User(
        id=_new_id(),
        nome=payload.nome.strip(),
        email=_normalise_email(str(payload.email)),
        password_hash=await hash_password_async(temp_password),
        ativo=True,
        is_superuser=False,
        exige_troca_senha=True,
    )
    try:
        db.add(user)
        await db.flush()
        add_audit(
            db,
            acao="usuario.criado",
            entidade="users",
            registro_id=user.id,
            usuario_id=context.user.id,
            ilpi_id=context.ilpi_id,
            valores_posteriores=_public_user(user),
            request=request,
        )
        if payload.perfil_id:
            await _assign_profile_to_user(
                db, context, user.id, payload.perfil_id, request, ilpi_id=context.ilpi_id
            )
        await db.commit()
        return {**_public_user(user), "senha_temporaria": temp_password}
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "EMAIL_DUPLICADO", "E-mail já cadastrado")
    except HTTPException:
        await db.rollback()
        raise


@usuarios_router.post("/{user_id}/perfis", status_code=201)
async def atribuir_perfil_usuario(
    user_id: str,
    payload: s.UsuarioPerfilAssign,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:atribuir_perfil")),
):
    _require_ilpi_context(context)
    # SEC-01: o alvo precisa ja ter vinculo ativo nesta ILPI. Sem isso, um admin
    # vincularia usuario de outra ILPI e, com reset-password, tomaria a conta.
    # 404 (mesmo contrato de _load_local_user) para nao revelar existencia.
    await _load_local_user(db, context, user_id)
    try:
        link = await _assign_profile_to_user(
            db, context, user_id, payload.perfil_id, request, ilpi_id=context.ilpi_id
        )
        await db.commit()
        return {"id": link.id, "usuario_id": link.usuario_id, "perfil_id": link.perfil_id, "ilpi_id": link.ilpi_id}
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "VINCULO_DUPLICADO", "Perfil já atribuído ao usuário")
    except HTTPException:
        await db.rollback()
        raise


async def _assign_profile_to_user(
    db: AsyncSession,
    context: SecurityContext,
    user_id: str,
    perfil_id: str,
    request: Request,
    *,
    ilpi_id: str,
) -> m.UsuarioIlpiPerfil:
    """Vincula usuario a um perfil institucional de `ilpi_id`.

    PLATFORM-1A: o tenant deixa de ser derivado de `context.ilpi_id` e passa a ser
    argumento EXPLICITO, keyword-only e sem default. O caminho institucional passa
    `context.ilpi_id`; o caminho de plataforma passa a ILPI do path, porque o
    operador global nao tem — nem deve ter — contexto institucional.
    Sem default implicito de proposito: esta funcao decide de que tenant o vinculo
    nasce, e um default silencioso aqui seria a origem exata de um vazamento.
    `context` segue em uso apenas como AUTORIA da auditoria.
    """
    target = (await db.execute(select(m.User).where(m.User.id == user_id))).scalar_one_or_none()
    if target is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND", "Usuário não encontrado")
    profile = (
        await db.execute(
            select(m.Perfil).where(
                m.Perfil.id == perfil_id,
                m.Perfil.ilpi_id == ilpi_id,
                m.Perfil.escopo == ILPI_SCOPE,
                m.Perfil.situacao == "ativo",
            )
        )
    ).scalar_one_or_none()
    if profile is None:
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERFIL_LOCAL_REQUIRED", "Perfil institucional obrigatório")
    if context.scope == ILPI_SCOPE:
        # #367 (D3): quem atribui dentro da ILPI so entrega perfil cujas permissoes
        # possui (mesma regra da matriz). O primeiro gestor, atribuido pela
        # plataforma em escopo global, segue o contrato proprio (platform.py).
        chaves = set((await db.execute(
            select(m.Permissao.chave).join(m.PerfilPermissao, m.PerfilPermissao.permissao_id == m.Permissao.id)
            .where(m.PerfilPermissao.perfil_id == profile.id))).scalars().all())
        _escalada(context, chaves)
    link = m.UsuarioIlpiPerfil(
        id=_new_id(),
        usuario_id=target.id,
        ilpi_id=ilpi_id,
        perfil_id=profile.id,
        situacao="ativo",
    )
    db.add(link)
    await db.flush()
    add_audit(
        db,
        acao="usuario_ilpi_perfil.criado",
        entidade="usuario_ilpi_perfis",
        registro_id=link.id,
        usuario_id=context.user.id,
        ilpi_id=ilpi_id,
        valores_posteriores={"usuario_id": target.id, "perfil_id": profile.id, "ilpi_id": ilpi_id},
        request=request,
    )
    return link


@usuarios_router.put("/{user_id}/perfil")
async def trocar_perfil_usuario(
    user_id: str,
    payload: s.UsuarioPerfilAssign,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:atribuir_perfil")),
):
    """#385 (E2.6, D11): troca o perfil de quem ja tem acesso nesta ILPI.

    O perfil novo substitui os ativos (que ficam inativos, com data final, sem
    apagar). Uma auditoria com antes e depois. Nao mexe em senha: so as sessoes
    desta ILPI sao encerradas, para o perfil novo valer no proximo login.
    Ninguem troca o proprio perfil (evita o gestor se rebaixar sem querer).
    """
    _require_ilpi_context(context)
    if user_id == context.user.id:
        raise _http_error(status.HTTP_403_FORBIDDEN, "TROCA_PROPRIO_PERFIL",
                          "Você não pode trocar o seu próprio perfil. Peça a outro gestor.")
    target = await _load_local_user(db, context, user_id)
    profile = (await db.execute(select(m.Perfil).where(
        m.Perfil.id == payload.perfil_id, m.Perfil.ilpi_id == context.ilpi_id,
        m.Perfil.escopo == ILPI_SCOPE, m.Perfil.situacao == "ativo"))).scalar_one_or_none()
    if profile is None:
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERFIL_LOCAL_REQUIRED", "Perfil institucional obrigatório")
    chaves = set((await db.execute(
        select(m.Permissao.chave).join(m.PerfilPermissao, m.PerfilPermissao.permissao_id == m.Permissao.id)
        .where(m.PerfilPermissao.perfil_id == profile.id))).scalars().all())
    _escalada(context, chaves)
    links = (await db.execute(select(m.UsuarioIlpiPerfil, m.Perfil.nome)
        .join(m.Perfil, m.Perfil.id == m.UsuarioIlpiPerfil.perfil_id)
        .where(m.UsuarioIlpiPerfil.usuario_id == target.id, m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id))).all()
    ativos = [(link, nome) for link, nome in links if link.situacao == "ativo"]
    if [link.perfil_id for link, _ in ativos] == [profile.id]:
        raise _http_error(status.HTTP_409_CONFLICT, "PERFIL_INALTERADO", "A pessoa já tem este perfil.")
    agora = _now()
    for link, _ in ativos:
        if link.perfil_id != profile.id:
            link.situacao, link.data_final = "inativo", agora
    novo = next((link for link, _ in links if link.perfil_id == profile.id), None)
    if novo is None:
        novo = m.UsuarioIlpiPerfil(id=_new_id(), usuario_id=target.id, ilpi_id=context.ilpi_id,
                                   perfil_id=profile.id, situacao="ativo")
        db.add(novo)
    else:
        novo.situacao, novo.data_inicial, novo.data_final = "ativo", agora, None
    await _revoke_context_refresh_tokens(db, target.id, context.ilpi_id)
    await db.flush()
    add_audit(
        db,
        acao="usuario.perfil_trocado",
        entidade="users",
        registro_id=target.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_anteriores={"usuario": target.nome, "perfis": sorted(nome for _, nome in ativos),
                            "perfil_ids": sorted(link.perfil_id for link, _ in ativos)},
        valores_posteriores={"usuario": target.nome, "perfis": [profile.nome], "perfil_ids": [profile.id]},
        request=request,
    )
    await db.commit()
    return {"usuario_id": target.id, "perfil_id": profile.id, "perfil_nome": profile.nome}


@usuarios_router.patch("/{user_id}/reset-password", response_model=s.ResetPasswordResponse)
async def reset_password_usuario(
    user_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:redefinir_senha")),
):
    # The institutional context is required before the target is read, so a
    # global profile cannot use this route to probe which user ids exist.
    _require_ilpi_context(context)
    target = (await db.execute(select(m.User).where(m.User.id == user_id))).scalar_one_or_none()
    if target is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND", "Usuário não encontrado")
    # The link check is unconditional: it must not depend on the caller scope.
    link_exists = (
        await db.execute(
            select(func.count()).select_from(m.UsuarioIlpiPerfil).where(
                m.UsuarioIlpiPerfil.usuario_id == target.id,
                m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id,
                m.UsuarioIlpiPerfil.situacao == "ativo",
            )
        )
    ).scalar_one()
    if link_exists == 0:
        raise _http_error(status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND", "Usuário não encontrado")
    temp_password = _temporary_password()
    target.password_hash = await hash_password_async(temp_password)
    target.exige_troca_senha = True
    await revoke_user_refresh_tokens(db, target.id)
    add_audit(
        db,
        acao="usuario.senha_redefinida",
        entidade="users",
        registro_id=target.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_posteriores={"exige_troca_senha": True},
        request=request,
    )
    await db.commit()
    return {"senha_temporaria": temp_password}


@funcionarios_router.post("/", response_model=s.FuncionarioResponse, status_code=201)
async def criar_funcionario(
    payload: s.FuncionarioAdminCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:criar")),
):
    _require_ilpi_context(context)
    data = _trim_strings(payload.model_dump(exclude_unset=True))
    criar_usuario = data.pop("criar_usuario", False)
    perfil_id = data.pop("perfil_id", None)
    _validate_professional_registration(data)
    employee = m.Funcionario(id=_new_id(), ilpi_id=context.ilpi_id, situacao="ativo", **data)
    temp_password = None
    try:
        db.add(employee)
        await db.flush()
        if criar_usuario and perfil_id:
            temp_password = _temporary_password()
            user = m.User(
                id=_new_id(),
                nome=employee.nome,
                email=employee.email,
                password_hash=await hash_password_async(temp_password),
                ativo=True,
                is_superuser=False,
                exige_troca_senha=True,
            )
            db.add(user)
            await db.flush()
            employee.usuario_id = user.id
            profile = (
                await db.execute(
                    select(m.Perfil).where(
                        m.Perfil.id == perfil_id,
                        m.Perfil.ilpi_id == context.ilpi_id,
                        m.Perfil.escopo == ILPI_SCOPE,
                        m.Perfil.situacao == "ativo",
                    )
                )
            ).scalar_one_or_none()
            if profile is None:
                raise _http_error(status.HTTP_403_FORBIDDEN, "PERFIL_LOCAL_REQUIRED", "Perfil institucional obrigatório")
            link = m.UsuarioIlpiPerfil(
                id=_new_id(),
                usuario_id=user.id,
                ilpi_id=context.ilpi_id,
                perfil_id=profile.id,
                situacao="ativo",
            )
            db.add(link)
            await db.flush()
            add_audit(
                db,
                acao="usuario_ilpi_perfil.criado",
                entidade="usuario_ilpi_perfis",
                registro_id=link.id,
                usuario_id=context.user.id,
                ilpi_id=context.ilpi_id,
                valores_posteriores={"usuario_id": user.id, "perfil_id": profile.id, "ilpi_id": context.ilpi_id},
                request=request,
            )
            add_audit(
                db,
                acao="usuario.criado",
                entidade="users",
                registro_id=user.id,
                usuario_id=context.user.id,
                ilpi_id=context.ilpi_id,
                valores_posteriores=_public_user(user),
                request=request,
            )
        add_audit(
            db,
            acao="funcionario.criado",
            entidade="funcionarios",
            registro_id=employee.id,
            usuario_id=context.user.id,
            ilpi_id=context.ilpi_id,
            valores_posteriores=_registration_snapshot(employee),
            request=request,
        )
        await db.commit()
        await db.refresh(employee)
        return _public_funcionario(employee, senha_temporaria=temp_password)
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "FUNCIONARIO_DUPLICADO", "Funcionário já cadastrado nesta ILPI")


@funcionarios_router.post("/{funcionario_id}/vincular-usuario", response_model=s.FuncionarioResponse)
async def vincular_usuario_funcionario(
    funcionario_id: str,
    payload: s.VincularUsuarioFuncionario,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:vincular_usuario")),
):
    _require_ilpi_context(context)
    employee = (
        await db.execute(
            select(m.Funcionario).where(m.Funcionario.id == funcionario_id, m.Funcionario.ilpi_id == context.ilpi_id)
        )
    ).scalar_one_or_none()
    if employee is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "FUNCIONARIO_NOT_FOUND", "Funcionário não encontrado")
    user = (await db.execute(select(m.User).where(m.User.id == payload.usuario_id))).scalar_one_or_none()
    if user is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND", "Usuário não encontrado")
    same_tenant = (
        await db.execute(
            select(func.count()).select_from(m.UsuarioIlpiPerfil).where(
                m.UsuarioIlpiPerfil.usuario_id == user.id,
                m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id,
                m.UsuarioIlpiPerfil.situacao == "ativo",
            )
        )
    ).scalar_one()
    if same_tenant == 0:
        # N4: mesmo 404 do id inexistente, para nao revelar usuario de outra ILPI.
        raise _http_error(status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND", "Usuário não encontrado")
    before = {"usuario_id": employee.usuario_id}
    employee.usuario_id = user.id
    add_audit(
        db,
        acao="funcionario.usuario_vinculado",
        entidade="funcionarios",
        registro_id=employee.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_anteriores=before,
        valores_posteriores={"usuario_id": user.id},
        request=request,
    )
    try:
        await db.commit()
        await db.refresh(employee)
        return employee
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "FUNCIONARIO_DUPLICADO", "Usuário já vinculado a funcionário nesta ILPI")


@perfis_router.get("/", response_model=list[s.PerfilResponse])
async def listar_perfis_locais(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("perfis:ler")),
):
    _require_ilpi_context(context)
    query = select(m.Perfil).where(
        m.Perfil.ilpi_id == context.ilpi_id,
        m.Perfil.escopo == ILPI_SCOPE,
    )
    result = await db.execute(query.order_by(m.Perfil.nome).offset(skip).limit(limit))
    return result.scalars().all()


@perfis_router.post("/", response_model=s.PerfilResponse, status_code=201)
async def criar_perfil(
    payload: s.PerfilAdminCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("perfis:criar")),
):
    _require_ilpi_context(context)
    if payload.chave == PLATFORM_SUPERUSER_KEY:
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERFIL_GLOBAL_FORBIDDEN", "Perfil global não permitido em contexto local")
    profile = m.Perfil(
        id=_new_id(),
        ilpi_id=context.ilpi_id,
        nome=payload.nome.strip(),
        chave=payload.chave.strip(),
        descricao=payload.descricao.strip() if payload.descricao else None,
        escopo=ILPI_SCOPE,
        situacao="ativo",
    )
    try:
        db.add(profile)
        await db.flush()
        add_audit(
            db,
            acao="perfil.criado",
            entidade="perfis",
            registro_id=profile.id,
            usuario_id=context.user.id,
            ilpi_id=context.ilpi_id,
            valores_posteriores={"chave": profile.chave, "escopo": profile.escopo},
            request=request,
        )
        await db.commit()
        await db.refresh(profile)
        return profile
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "PERFIL_DUPLICADO", "Perfil já existe nesta ILPI")


def _permission_allowed_for_local(permission: m.Permissao) -> bool:
    # #367 (D3): regra unica de `security`; modulos assistenciais deixam de ser
    # recusados aqui. A protecao passa a ser a anti-escalada e o perfil do sistema.
    return permissao_concedivel_ilpi(permission.chave, permission.modulo)


def _escalada(context: SecurityContext, chaves: set[str]) -> None:
    """Anti-escalada (#367): so concede o que possui; excecao nomeada do `ilpi_admin` da propria ILPI."""
    if chaves - set(context.permission_keys) and not administra_a_ilpi(context):
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERMISSAO_ESCALATION", "Você não pode conceder permissões que não possui")


@perfis_router.put("/{perfil_id}/permissoes")
async def atualizar_permissoes_perfil(
    perfil_id: str,
    payload: s.PerfilPermissoesUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("perfis:atribuir_permissao")),
):
    _require_ilpi_context(context)
    profile = (
        await db.execute(
            select(m.Perfil).where(m.Perfil.id == perfil_id, m.Perfil.ilpi_id == context.ilpi_id, m.Perfil.escopo == ILPI_SCOPE)
        )
    ).scalar_one_or_none()
    if profile is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "PERFIL_NOT_FOUND", "Perfil não encontrado")
    if profile.chave == ILPI_ADMIN_KEY:
        # #367 (R2): perfil do sistema. Tem tudo o que e concedivel e nao se edita,
        # para a ILPI nunca ficar sem quem a administre.
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERFIL_SISTEMA", "O perfil do Gestor/Administrador da ILPI não é editável")
    permissions = (
        await db.execute(select(m.Permissao).where(m.Permissao.chave.in_(payload.permissoes)))
    ).scalars().all()
    found = {permission.chave for permission in permissions}
    if found != set(payload.permissoes):
        raise _http_error(status.HTTP_404_NOT_FOUND, "PERMISSAO_NOT_FOUND", "Permissão não encontrada")
    if any(not _permission_allowed_for_local(permission) for permission in permissions):
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERMISSAO_FORBIDDEN", "Permissão não permitida nesta fase")
    ja_tinha = set((await db.execute(
        select(m.Permissao.chave).join(m.PerfilPermissao, m.PerfilPermissao.permissao_id == m.Permissao.id)
        .where(m.PerfilPermissao.perfil_id == profile.id))).scalars().all())
    vedadas = sorted(p.chave for p in permissions if vedada_ao_perfil(profile.chave, p.chave) and p.chave not in ja_tinha)
    if vedadas:
        # E2.0: a matriz proíbe estas ações a este perfil padrão (ex.: prescrever
        # fora do Médico, ato clínico no Gestor). Concedê-las não teria efeito.
        raise _http_error(status.HTTP_403_FORBIDDEN, "PERMISSAO_VEDADA_AO_PERFIL",
                          f"Este perfil não pode receber: {', '.join(vedadas)}")
    existing = (
        await db.execute(select(m.PerfilPermissao).where(m.PerfilPermissao.perfil_id == profile.id))
    ).scalars().all()
    before = [item.permissao_id for item in existing]
    antes = set(
        (await db.execute(select(m.Permissao.chave).where(m.Permissao.id.in_(before)))).scalars().all()
    ) if before else set()
    _escalada(context, found - antes)
    for item in existing:
        await db.delete(item)
    for permission in permissions:
        db.add(m.PerfilPermissao(perfil_id=profile.id, permissao_id=permission.id))
    add_audit(
        db,
        acao="perfil.permissoes_atualizadas",
        entidade="perfis",
        registro_id=profile.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_anteriores={"permissoes": before},
        valores_posteriores={"permissoes": sorted(payload.permissoes)},
        request=request,
    )
    await db.commit()
    return {"perfil_id": profile.id, "permissoes": sorted(payload.permissoes)}


@perfis_router.get("/{perfil_id}/permissoes", response_model=s.PerfilPermissoesResponse)
async def listar_permissoes_perfil(
    perfil_id: str,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("perfis:ler")),
):
    """UX-10 (#98): permissões reais de um perfil local, somente leitura.

    Sem esta leitura a tela de perfis não sabia o que o perfil tinha e partia
    de "tudo marcado"; como o PUT substitui a lista inteira, salvar concedia ou
    apagava permissões sem intenção. Mesmo filtro de tenant/escopo do PUT:
    perfil de outra ILPI (ou global) responde 404.
    """
    _require_ilpi_context(context)
    profile = (
        await db.execute(
            select(m.Perfil).where(m.Perfil.id == perfil_id, m.Perfil.ilpi_id == context.ilpi_id, m.Perfil.escopo == ILPI_SCOPE)
        )
    ).scalar_one_or_none()
    if profile is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "PERFIL_NOT_FOUND", "Perfil não encontrado")
    permissions = (
        await db.execute(
            select(m.Permissao)
            .join(m.PerfilPermissao, m.PerfilPermissao.permissao_id == m.Permissao.id)
            .where(m.PerfilPermissao.perfil_id == profile.id)
            .order_by(m.Permissao.modulo, m.Permissao.acao)
        )
    ).scalars().all()
    items = [
        {
            "chave": permission.chave,
            "modulo": permission.modulo,
            "acao": permission.acao,
            "descricao": permission.descricao,
            "editavel": _permission_allowed_for_local(permission),
            # E2.0: a matriz proibe a chave a este perfil; na sessao ela nao vale.
            "vedada": vedada_ao_perfil(profile.chave, permission.chave),
        }
        for permission in permissions
    ]
    sistema = profile.chave == ILPI_ADMIN_KEY
    return {
        "perfil_id": profile.id,
        "permissoes": items,
        "editavel": not sistema and all(item["editavel"] for item in items),
        "perfil_padrao": profile.chave in PERFIS_PADRAO_ILPI,
        "perfil_sistema": sistema,
    }


@funcionarios_router.get("/", response_model=list[s.FuncionarioResponse])
async def listar_funcionarios(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    situacao: str | None = None,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:ler")),
):
    _require_ilpi_context(context)
    query = select(m.Funcionario).where(m.Funcionario.ilpi_id == context.ilpi_id)
    if situacao:
        query = query.where(m.Funcionario.situacao == situacao)
    result = await db.execute(query.order_by(m.Funcionario.created_at.desc()).offset(skip).limit(limit))
    return result.scalars().all()


@funcionarios_router.get("/{funcionario_id}", response_model=s.FuncionarioResponse)
async def obter_funcionario(
    funcionario_id: str,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:ler")),
):
    _require_ilpi_context(context)
    employee = (
        await db.execute(
            select(m.Funcionario).where(m.Funcionario.id == funcionario_id, m.Funcionario.ilpi_id == context.ilpi_id)
        )
    ).scalar_one_or_none()
    if employee is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "FUNCIONARIO_NOT_FOUND", "Funcionário não encontrado")
    return employee


@funcionarios_router.put("/{funcionario_id}", response_model=s.FuncionarioResponse)
async def atualizar_funcionario(
    funcionario_id: str,
    payload: s.FuncionarioUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:atualizar")),
):
    _require_ilpi_context(context)
    employee = (
        await db.execute(
            select(m.Funcionario).where(m.Funcionario.id == funcionario_id, m.Funcionario.ilpi_id == context.ilpi_id)
        )
    ).scalar_one_or_none()
    if employee is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "FUNCIONARIO_NOT_FOUND", "Funcionário não encontrado")
    before = _registration_snapshot(employee)
    data = _trim_strings(payload.model_dump(exclude_unset=True))
    _validate_professional_registration(data)
    for key, value in data.items():
        setattr(employee, key, value)
    add_audit(
        db,
        acao="funcionario.atualizado",
        entidade="funcionarios",
        registro_id=employee.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_anteriores=before,
        valores_posteriores=_registration_snapshot(employee),
        request=request,
    )
    try:
        await db.commit()
        await db.refresh(employee)
        return employee
    except IntegrityError:
        await db.rollback()
        raise _http_error(status.HTTP_409_CONFLICT, "FUNCIONARIO_DUPLICADO", "Funcionário já cadastrado nesta ILPI")


@funcionarios_router.delete("/{funcionario_id}", status_code=204)
async def inativar_funcionario(
    funcionario_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:inativar")),
):
    _require_ilpi_context(context)
    employee = (
        await db.execute(
            select(m.Funcionario).where(m.Funcionario.id == funcionario_id, m.Funcionario.ilpi_id == context.ilpi_id)
        )
    ).scalar_one_or_none()
    if employee is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "FUNCIONARIO_NOT_FOUND", "Funcionário não encontrado")
    if employee.situacao == "inativo":
        raise _http_error(status.HTTP_409_CONFLICT, "FUNCIONARIO_JA_INATIVO", "Funcionário já está inativo")
    before = _registration_snapshot(employee)
    employee.situacao = "inativo"
    add_audit(
        db,
        acao="funcionario.inativado",
        entidade="funcionarios",
        registro_id=employee.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_anteriores=before,
        valores_posteriores=_registration_snapshot(employee),
        request=request,
    )
    await db.commit()
    return None


@funcionarios_router.delete("/{funcionario_id}/vincular-usuario", status_code=200)
async def desvincular_usuario_funcionario(
    funcionario_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("funcionarios:vincular_usuario")),
):
    _require_ilpi_context(context)
    employee = (
        await db.execute(
            select(m.Funcionario).where(m.Funcionario.id == funcionario_id, m.Funcionario.ilpi_id == context.ilpi_id)
        )
    ).scalar_one_or_none()
    if employee is None:
        raise _http_error(status.HTTP_404_NOT_FOUND, "FUNCIONARIO_NOT_FOUND", "Funcionário não encontrado")
    if employee.usuario_id is None:
        raise _http_error(status.HTTP_409_CONFLICT, "SEM_VINCULO", "Funcionário não possui usuário vinculado")
    before = {"usuario_id": employee.usuario_id}
    user_id = employee.usuario_id
    employee.usuario_id = None
    await _revoke_context_refresh_tokens(db, user_id, context.ilpi_id)
    add_audit(
        db,
        acao="funcionario.usuario_desvinculado",
        entidade="funcionarios",
        registro_id=employee.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_anteriores=before,
        valores_posteriores={"usuario_id": None},
        request=request,
    )
    await db.commit()
    await db.refresh(employee)
    return {"id": employee.id, "usuario_id": None}


@usuarios_router.get("/", response_model=list[s.UsuarioLocalResponse])
async def listar_usuarios_locais(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:ler")),
):
    _require_ilpi_context(context)
    query = (
        select(m.User)
        .join(m.UsuarioIlpiPerfil, m.UsuarioIlpiPerfil.usuario_id == m.User.id)
        .where(m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id, m.UsuarioIlpiPerfil.situacao == "ativo")
        .distinct()
    )
    usuarios = (await db.execute(query.order_by(m.User.created_at.desc()).offset(skip).limit(limit))).scalars().all()
    # #385 (E2.6): perfil ativo de cada pessoa nesta ILPI, para a ficha mostrar e trocar.
    perfis: dict[str, list[dict]] = {}
    if usuarios:
        linhas = (await db.execute(
            select(m.UsuarioIlpiPerfil.usuario_id, m.Perfil.id, m.Perfil.nome)
            .join(m.Perfil, m.Perfil.id == m.UsuarioIlpiPerfil.perfil_id)
            .where(m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id, m.UsuarioIlpiPerfil.situacao == "ativo",
                   m.UsuarioIlpiPerfil.usuario_id.in_([u.id for u in usuarios])))).all()
        for usuario_id, perfil_id, nome in linhas:
            perfis.setdefault(usuario_id, []).append({"id": perfil_id, "nome": nome})
    return [{**s.UserResponse.model_validate(u).model_dump(), "perfis": perfis.get(u.id, [])} for u in usuarios]


@usuarios_router.get("/{user_id}", response_model=s.UserResponse)
async def obter_usuario_local(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:ler")),
):
    _require_ilpi_context(context)
    user = await _load_local_user(db, context, user_id)
    return user


@usuarios_router.put("/{user_id}", response_model=s.UserResponse)
async def atualizar_usuario_local(
    user_id: str,
    payload: s.UsuarioAdminUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:atualizar")),
):
    _require_ilpi_context(context)
    user = await _load_local_user(db, context, user_id)
    data = _trim_strings(payload.model_dump(exclude_unset=True))
    for key, value in data.items():
        setattr(user, key, value)
    add_audit(
        db,
        acao="usuario.atualizado",
        entidade="users",
        registro_id=user.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_posteriores=_public_user(user),
        request=request,
    )
    await db.commit()
    await db.refresh(user)
    return user


@usuarios_router.delete("/{user_id}/acesso", status_code=200)
async def revogar_acesso_local(
    user_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("usuarios:inativar")),
):
    _require_ilpi_context(context)
    user = await _load_local_user(db, context, user_id)
    links = (
        await db.execute(
            select(m.UsuarioIlpiPerfil).where(
                m.UsuarioIlpiPerfil.usuario_id == user.id,
                m.UsuarioIlpiPerfil.ilpi_id == context.ilpi_id,
                m.UsuarioIlpiPerfil.situacao == "ativo",
            )
        )
    ).scalars().all()
    for link in links:
        link.situacao = "inativo"
        link.data_final = _now()
    await _revoke_context_refresh_tokens(db, user.id, context.ilpi_id)
    add_audit(
        db,
        acao="usuario.acesso_revogado",
        entidade="users",
        registro_id=user.id,
        usuario_id=context.user.id,
        ilpi_id=context.ilpi_id,
        valores_posteriores={"situacao": "inativo"},
        request=request,
    )
    await db.commit()
    return {"usuario_id": user.id, "acesso_revogado": True}


@permissoes_router.get("/")
async def listar_permissoes(
    db: AsyncSession = Depends(get_db),
    context: SecurityContext = Depends(require_permission("permissoes:ler")),
):
    query = select(m.Permissao).order_by(m.Permissao.modulo, m.Permissao.acao)
    permissions = (await db.execute(query)).scalars().all()
    if context.scope == ILPI_SCOPE:
        permissions = [permission for permission in permissions if _permission_allowed_for_local(permission)]
    return [
        {
            "id": permission.id,
            "modulo": permission.modulo,
            "acao": permission.acao,
            "chave": permission.chave,
            "descricao": permission.descricao,
        }
        for permission in permissions
    ]
