"""#333: limite de senha do bcrypt, login sem enumeracao por tempo, bcrypt fora do
event loop e JWT_ALGORITHM fechado.

Os testes de tempo sao FUNCIONAIS (quantas comparacoes bcrypt aconteceram, em que
thread), nunca cronometrados: medir milissegundos seria instavel em CI.

Um banco descartavel por modulo. Nenhum teste toca storage/app.db.
"""

from __future__ import annotations

import asyncio
import pathlib
import sys
import threading
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from tests.db_safety import run_alembic

ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from src import main  # noqa: E402
from src.application import auth  # noqa: E402
from src.application import schemas as s  # noqa: E402
from src.domain.validators import PASSWORD_MAX_BYTES, PASSWORD_MAX_BYTES_MESSAGE  # noqa: E402
from src.infrastructure import database  # noqa: E402
from src.infrastructure import models as m  # noqa: E402

SENHA = "SenhaInicial123A"
SENHA_NOVA = "SenhaNova456B"

# 72 bytes exatos (ASCII), 73 bytes (ASCII) e 73 bytes com so 38 caracteres:
# "é" ocupa 2 bytes em UTF-8, entao o limite tem de ser contado em bytes.
SENHA_72_BYTES = "Aa1" + "b" * 69
SENHA_73_BYTES = "Aa1" + "b" * 70
SENHA_73_BYTES_ACENTUADA = "Aa1" + "é" * 35


# ------------------------------------------------------------- infra ------

@pytest.fixture(scope="module")
def banco_333(tmp_path_factory) -> pathlib.Path:
    caminho = tmp_path_factory.mktemp("i333") / "i333.db"
    url = f"sqlite+aiosqlite:///{caminho.resolve().as_posix()}"
    resultado = run_alembic(url, "upgrade", "head")
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    return caminho


def _executa(caminho: pathlib.Path, cenario) -> None:
    async def com_cliente():
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{caminho.resolve().as_posix()}", poolclass=NullPool
        )
        factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

        async def override_get_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        main.app.dependency_overrides[main.get_db] = override_get_db
        main.app.dependency_overrides[database.get_db] = override_get_db
        auth._rate_store.clear()
        transport = httpx.ASGITransport(app=main.app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                async with factory() as session:
                    return await cenario(client, session)
        finally:
            main.app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(com_cliente())


async def _criar_usuario(session: AsyncSession, *, password_hash: str | None = None) -> m.User:
    """Usuario de primeiro acesso: o login volta 200 sem precisar de ILPI."""
    sufixo = uuid.uuid4().hex[:10]
    usuario = m.User(
        id=str(uuid.uuid4()),
        nome=f"Usuario 333 {sufixo}",
        email=f"i333-{sufixo}@i333.com.br",
        password_hash=password_hash if password_hash is not None else auth.hash_password(SENHA),
        ativo=True,
        is_superuser=False,
        exige_troca_senha=True,
    )
    session.add(usuario)
    await session.commit()
    return usuario


async def _login(client: httpx.AsyncClient, email: str, senha: str) -> httpx.Response:
    return await client.post("/api/auth/token", json={"email": email, "password": senha})


def _espiar_verify_password(monkeypatch) -> list[str]:
    """Registra cada comparacao bcrypt (o hash comparado), sem alterar o resultado."""
    chamadas: list[str] = []
    original = auth.verify_password

    def espiao(password: str, hashed: str) -> bool:
        chamadas.append(hashed)
        return original(password, hashed)

    monkeypatch.setattr(auth, "verify_password", espiao)
    return chamadas


# ------------------------------------------------- 1. limite de 72 bytes ----

ESQUEMAS_DE_SENHA_NOVA = [
    pytest.param(
        lambda nova: s.PasswordUpdate(senha_atual="x", nova_senha=nova, confirmar_senha=nova),
        id="PasswordUpdate",
    ),
    pytest.param(
        lambda nova: s.PrimeiroAcessoUpdate(nova_senha=nova, confirmar=nova),
        id="PrimeiroAcessoUpdate",
    ),
]


def test_amostras_tem_o_tamanho_que_o_teste_afirma():
    assert len(SENHA_72_BYTES.encode("utf-8")) == PASSWORD_MAX_BYTES == 72
    assert len(SENHA_73_BYTES.encode("utf-8")) == 73
    assert len(SENHA_73_BYTES_ACENTUADA.encode("utf-8")) == 73
    assert len(SENHA_73_BYTES_ACENTUADA) < PASSWORD_MAX_BYTES


@pytest.mark.parametrize("construir", ESQUEMAS_DE_SENHA_NOVA)
@pytest.mark.parametrize("senha", [SENHA_73_BYTES, SENHA_73_BYTES_ACENTUADA], ids=["ascii", "acentuada"])
def test_senha_acima_de_72_bytes_e_recusada_com_mensagem_exata(construir, senha):
    with pytest.raises(ValidationError) as erro:
        construir(senha)
    mensagens = [e["msg"] for e in erro.value.errors()]
    assert mensagens == [PASSWORD_MAX_BYTES_MESSAGE]
    assert PASSWORD_MAX_BYTES_MESSAGE == "A senha deve ter no máximo 72 bytes (cerca de 72 caracteres simples)"


@pytest.mark.parametrize("construir", ESQUEMAS_DE_SENHA_NOVA)
def test_senha_de_exatamente_72_bytes_e_aceita(construir):
    construir(SENHA_72_BYTES)


@pytest.mark.parametrize(
    ("senha", "mensagem"),
    [
        ("semmaiuscula1", "Senha deve conter letra maiúscula"),
        ("SEMMINUSCULA1", "Senha deve conter letra minúscula"),
        ("SemNumeroAqui", "Senha deve conter número"),
    ],
)
def test_mensagens_de_senha_chegam_sem_prefixo_do_pydantic(senha, mensagem):
    """Com ValueError o Pydantic prefixava "Value error, ", e a tela mostrava o prefixo."""
    with pytest.raises(ValidationError) as erro:
        s.PasswordUpdate(senha_atual="x", nova_senha=senha, confirmar_senha=senha)
    assert [e["msg"] for e in erro.value.errors()] == [mensagem]


def test_troca_de_senha_acima_de_72_bytes_responde_422_e_nao_altera_a_senha(banco_333):
    async def cenario(client, session):
        usuario = await _criar_usuario(session)
        login = await _login(client, usuario.email, SENHA)
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]

        troca = await client.put(
            "/api/auth/password",
            headers={"Authorization": f"Bearer {token}"},
            json={"senha_atual": SENHA, "nova_senha": SENHA_73_BYTES, "confirmar_senha": SENHA_73_BYTES},
        )
        assert troca.status_code == 422, troca.text
        assert [d["msg"] for d in troca.json()["detail"]] == [PASSWORD_MAX_BYTES_MESSAGE]

        await session.refresh(usuario)
        assert auth.verify_password(SENHA, usuario.password_hash)
        assert usuario.exige_troca_senha is True

    _executa(banco_333, cenario)


# ------------------------------------- 2. login sem enumeracao por tempo ----

def test_login_de_email_inexistente_faz_uma_comparacao_bcrypt(banco_333, monkeypatch):
    chamadas = _espiar_verify_password(monkeypatch)

    async def cenario(client, session):
        email = f"nao-existe-{uuid.uuid4().hex[:8]}@i333.com.br"
        resposta = await _login(client, email, SENHA)
        assert resposta.status_code == 401, resposta.text
        assert resposta.json()["detail"] == "Credenciais inválidas"
        # A falha continua contando para o limite por conta.
        assert len(auth._rate_store.get(f"login-fail:{email}", [])) == 1

    _executa(banco_333, cenario)
    assert chamadas == [auth._dummy_password_hash()]


def test_login_de_conta_sem_senha_utilizavel_tambem_compara_com_o_hash_ficticio(banco_333, monkeypatch):
    """Conta com password_hash "!" (ex.: familiar antes de liberar o portal)."""
    chamadas = _espiar_verify_password(monkeypatch)

    async def cenario(client, session):
        usuario = await _criar_usuario(session, password_hash="!")
        resposta = await _login(client, usuario.email, SENHA)
        assert resposta.status_code == 401, resposta.text
        assert resposta.json()["detail"] == "Credenciais inválidas"

    _executa(banco_333, cenario)
    assert chamadas == [auth._dummy_password_hash()]


def test_login_de_conta_existente_compara_com_o_hash_real(banco_333, monkeypatch):
    chamadas = _espiar_verify_password(monkeypatch)
    hashes: list[str] = []

    async def cenario(client, session):
        usuario = await _criar_usuario(session)
        hashes.append(usuario.password_hash)
        errada = await _login(client, usuario.email, "SenhaErrada999Z")
        assert errada.status_code == 401, errada.text
        certa = await _login(client, usuario.email, SENHA)
        assert certa.status_code == 200, certa.text

    _executa(banco_333, cenario)
    assert chamadas == [hashes[0], hashes[0]]


def test_hash_ficticio_e_gerado_uma_vez_e_tem_o_custo_dos_reais():
    ficticio = auth._dummy_password_hash()
    assert auth._dummy_password_hash() is ficticio
    real = auth.hash_password(SENHA)
    # "$2b$12$...": mesmo prefixo de algoritmo e mesmo fator de custo.
    assert ficticio[:7] == real[:7]


# ------------------------------------------ 3. bcrypt fora do event loop ----

def test_login_e_troca_de_senha_rodam_o_bcrypt_fora_da_thread_do_event_loop(banco_333, monkeypatch):
    threads_do_bcrypt: list[tuple[str, int]] = []
    hashpw, checkpw = auth.bcrypt.hashpw, auth.bcrypt.checkpw

    def registrar(nome, funcao):
        def espiao(*args, **kwargs):
            threads_do_bcrypt.append((nome, threading.get_ident()))
            return funcao(*args, **kwargs)
        return espiao

    monkeypatch.setattr(auth.bcrypt, "hashpw", registrar("hashpw", hashpw))
    monkeypatch.setattr(auth.bcrypt, "checkpw", registrar("checkpw", checkpw))
    thread_do_loop: list[int] = []

    async def cenario(client, session):
        thread_do_loop.append(threading.get_ident())
        usuario = await _criar_usuario(session)
        threads_do_bcrypt.clear()  # o hash do cadastro acima e do proprio teste

        login = await _login(client, usuario.email, SENHA)
        assert login.status_code == 200, login.text
        troca = await client.put(
            "/api/auth/password",
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
            json={"senha_atual": SENHA, "nova_senha": SENHA_NOVA, "confirmar_senha": SENHA_NOVA},
        )
        assert troca.status_code == 200, troca.text

    _executa(banco_333, cenario)
    nomes = [nome for nome, _ in threads_do_bcrypt]
    assert nomes.count("checkpw") == 2 and nomes.count("hashpw") == 1, nomes
    assert all(ident != thread_do_loop[0] for _, ident in threads_do_bcrypt)


def test_rotas_async_nao_chamam_mais_o_bcrypt_sincrono():
    """Guarda estatica: as rotas usam as versoes *_async; so o bootstrap (script
    sincrono) e o proprio auth.py mantem as sincronas."""
    src = BACKEND / "src"
    permitidos = {src / "application" / "auth.py", src / "scripts" / "bootstrap.py"}
    import re

    padrao = re.compile(r"\b(hash_password|verify_password)\(")
    ofensores = [
        str(caminho.relative_to(src))
        for caminho in src.rglob("*.py")
        if caminho not in permitidos and padrao.search(caminho.read_text(encoding="utf-8"))
    ]
    assert ofensores == []


# ------------------------------------------------ 4. JWT_ALGORITHM fechado ----

def test_jwt_algorithm_ausente_usa_hs256():
    assert auth.resolve_jwt_algorithm({}) == "HS256"


def test_jwt_algorithm_hs256_explicito_e_aceito():
    assert auth.resolve_jwt_algorithm({"JWT_ALGORITHM": "HS256"}) == "HS256"


@pytest.mark.parametrize("valor", ["none", "None", "RS256", "HS512", "hs256", "", " HS256"])
def test_jwt_algorithm_fora_da_lista_falha_no_boot(valor):
    with pytest.raises(auth.InsecureJWTAlgorithmError) as erro:
        auth.resolve_jwt_algorithm({"JWT_ALGORITHM": valor})
    assert "JWT_ALGORITHM" in str(erro.value)


def test_aplicacao_resolve_o_algoritmo_pela_lista():
    assert auth.JWT_ALGORITHM in auth.JWT_ALGORITHMS_PERMITIDOS
