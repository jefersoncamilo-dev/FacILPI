# FáciLPI — Gestão, Cuidados e Conformidade

Plataforma SaaS para gestão completa de Instituições de Longa Permanência para Idosos (ILPI), cobrindo toda a jornada do residente: pré-admissão → admissão → avaliações → grau de dependência → Plano de Cuidados/PAIS → programação → Meu Plantão → execução diária → prontuário → intercorrências → passagem de plantão → supervisão → auditoria e relatórios. Residente no centro da operação, isolamento completo por ILPI, rastreabilidade e conformidade regulatória.

> As instruções de execução abaixo foram revisadas em 12/2026 contra o código, o
> `docker-compose*.yml` e o CI. Em qualquer conflito prevalecem o código integrado e
> os documentos em `docs/`. Regras de engenharia: `AGENTS.md`; guia técnico detalhado:
> `CLAUDE.md`.

## Estado operacional

Snapshot; confirme no GitHub quando a atualidade importar.

```
OFF_HOST_COPY              = VERIFIED
OFF_HOST_RECOVERY_CHAIN    = VERIFIED
POSTGRES_DISASTER_RESTORE  = VERIFIED
DISASTER_RECOVERY_OFF_HOST = VERIFIED
BACKUP_DR                  = CLOSED
READY_FOR_VPS              = YES

FEATURE_FREEZE             = ACTIVE
PILOT_GO                   = NOT_EVALUATED
REAL_DATA                  = BLOCKED
```

O backup local, a cópia off-host cifrada e o disaster recovery completo foram
provados de ponta a ponta com dados sintéticos: `pg_dump -Fc` real → `age` →
Backblaze B2 com Object Lock → **destruição do ambiente de origem** →
recuperação exclusivamente off-host → `pg_restore` em PostgreSQL novo →
validação pela própria aplicação.

Fontes autoritativas: [`docs/RUNBOOK_BACKUP_RESTORE.md`](docs/RUNBOOK_BACKUP_RESTORE.md),
[`docs/RUNBOOK_OFFHOST.md`](docs/RUNBOOK_OFFHOST.md) e
[`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md).


## Stack

- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2 **async** (`asyncpg` / `aiosqlite`), Alembic, Pydantic v2, PyJWT + bcrypt, Uvicorn (1 worker; ver `docs/RUNBOOK_PILOT.md`, #211)
- **Frontend:** React 18, TypeScript 5, Vite 6, React Router 7, Tailwind CSS 4, componentes Radix no padrão shadcn, Axios
- **Banco:** PostgreSQL 16 (piloto, homologação e dev via Docker); SQLite apenas para desenvolvimento nativo e testes descartáveis
- **Infra do piloto:** Docker Compose com Caddy (TLS) na borda, backend, frontend (nginx) e PostgreSQL em rede interna
- **Sessão:** access token em cookie `HttpOnly` + CSRF double-submit; refresh token opaco com revogação

## Requisitos

- Python 3.11 (`.python-version`) e Node 22 (`.nvmrc`, mesma versão do CI)
- ou Docker com Compose v2

## Bancos protegidos

`storage/app.db` e `backend/storage/app.db` são bancos **históricos**. A aplicação, o Alembic e os testes recusam usá-los. Nunca aponte `DATABASE_URL` para eles; não há valor padrão para `DATABASE_URL`.

## Desenvolvimento com Docker

`docker-compose.dev.yml` sobe PostgreSQL descartável, backend com `--reload` e Vite, publicados só em `127.0.0.1`. O `docker-compose.yml` é o stack do **piloto** e não serve para desenvolvimento.

```powershell
$env:FACILPI_DEV_JWT_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
docker compose -f docker-compose.dev.yml up -d --build
docker compose -f docker-compose.dev.yml run --rm backend alembic upgrade head
```

- Frontend: http://localhost:5173 · API: http://localhost:8000/api/health · Swagger: http://localhost:8000/docs
- PostgreSQL de dev: `127.0.0.1:55432`, banco `facilpi_dev` (credenciais locais no próprio compose)
- Porta ocupada? Defina `FACILPI_DEV_WEB_PORT`, `FACILPI_DEV_API_PORT` e/ou `FACILPI_DEV_DB_PORT` antes do `up` (ex.: `$env:FACILPI_DEV_API_PORT = '18000'`); CORS e `VITE_API_BASE_URL` acompanham.
- A primeira subida do frontend roda `npm ci` dentro do container (alguns minutos); as seguintes só reinstalam se o `package-lock.json` mudar.
- Primeiro usuário (operador da plataforma), uma vez por banco:

```powershell
$env:BOOTSTRAP_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(24))"
docker compose -f docker-compose.dev.yml run --rm -e BOOTSTRAP_TOKEN -e BOOTSTRAP_TOKEN_INPUT=$env:BOOTSTRAP_TOKEN backend python -m src.scripts.bootstrap --show-password
```

- Recomeçar do zero (apaga os dados de dev): `docker compose -f docker-compose.dev.yml down -v`

## Desenvolvimento nativo

Backend (`backend/`):

```powershell
cd backend
pip install -r requirements-dev.txt -c constraints.txt
$env:ENVIRONMENT = 'development'
$env:DATABASE_URL = 'sqlite+aiosqlite:///./storage/dev.db'   # ou postgresql+asyncpg://...
$env:JWT_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
alembic upgrade head
uvicorn src.main:app --reload --port 8000
```

Frontend (`frontend/`):

```powershell
cd frontend
npm ci
npm run dev        # http://localhost:5173; API em VITE_API_BASE_URL (padrão http://localhost:8000/api)
```

Variáveis disponíveis: `backend/.env.example` e `frontend/.env.example` (o backend lê variáveis de ambiente, não carrega arquivo `.env` sozinho). `VITE_*` nunca pode conter segredo.

## Testes

Os mesmos comandos do CI (`.github/workflows/ci.yml`):

```powershell
# backend/
python -m pytest -rs -n auto --dist loadgroup

# frontend/
npm run lint
npm run test
npx tsc --noEmit -p tsconfig.json
npm run build
npx playwright test    # E2E: cria banco SQLite descartável e sobe backend + Vite sozinho
```

Sem as variáveis `*_TEST_POSTGRES_URL`, a suíte backend roda só em SQLite. A matriz PostgreSQL (portas, databases e variáveis) está descrita no job `backend-postgres` do CI.

## Piloto e operação

Deploy, bootstrap, backup e restauração: `docs/RUNBOOK_PILOT.md`, `docs/RUNBOOK_BACKUP_RESTORE.md`, `docs/RUNBOOK_OFFHOST.md` e `docs/RUNBOOK_HOMOLOGACAO.md`. O modelo de variáveis do piloto é o `.env.example` da raiz.

## Estrutura

```
backend/src/main.py            app FastAPI e rotas
backend/src/application/       casos de uso e routers por módulo
backend/src/infrastructure/    engine async, modelos ORM, guard dos bancos protegidos
backend/alembic/versions/      migrations sequenciais
backend/tests/                 pytest
frontend/src/pages/            telas
frontend/src/components/       componentes (ui/ = primitivos estilo shadcn)
frontend/src/services/         clientes da API
frontend/e2e/                  Playwright
docker/                        Dockerfiles e Caddyfile
docs/                          governança, arquitetura, regras de domínio, status, runbooks
```

`Project.md`, `Prompt.txt` e `config/*.md` são documentos históricos da fase inicial.
