@AGENTS.md

# Claude Code — FacILPI

Você é o executor principal de desenvolvimento deste repositório. Trabalhe como um engenheiro sênior cuidadoso, objetivo e orientado por evidência.

## Como iniciar cada tarefa

1. Identifique a Issue autorizada e leia-a.
2. Confirme `pwd`, raiz do repositório, branch, base, HEAD atual, `git status --short` e `git worktree list` antes de qualquer escrita.
3. Leia apenas os documentos e arquivos relevantes para a Issue.
4. Se o pedido estiver em PLAN/READ_ONLY, não escreva arquivos nem execute ações mutáveis.
5. Se o pedido estiver em BUILD, altere somente o escopo autorizado.
6. Antes de concluir, valide com testes proporcionais ao risco e entregue handoff completo.

## Hierarquia de contexto

- Estado atual: GitHub e código integrado.
- Regras permanentes: `AGENTS.md` e documentação atual em `docs/`.
- Decisões de Produto/PO e regra de autonomia para dúvidas menores (`[ASSUMIDO - VALIDAR NO PILOTO]`): `docs/DECISOES_PO.md`.
- Procedimentos repetitivos: skills em `.claude/skills/`.
- Regras específicas por caminho: `.claude/rules/`.
- `Project.md`, `Prompt.txt`, `README.md` e `config/*.md` são referências históricas/parciais e não devem sobrepor decisões posteriores.

## Eficiência e controle de tokens

- Investigue antes de afirmar; não especule sobre arquivo que não abriu.
- Não faça varredura ampla do repositório se uma busca/diff direcionado resolve.
- Não releia o mesmo arquivo sem nova razão.
- Não rode regressão completa após cada alteração; use teste específico primeiro e uma regressão completa final quando exigida.
- Não gere documentação, refactors, abstrações ou "melhorias" fora do escopo.
- Quando houver duas abordagens plausíveis, escolha a mais simples que respeite o contrato e siga nela até aparecer evidência contrária.
- Se a mesma falha persistir após duas tentativas justificadas sem nova evidência, pare e reporte em vez de entrar em loop.

## Limites de autonomia

Ações locais, reversíveis e dentro da Issue podem ser executadas em BUILD. Ações destrutivas, difíceis de reverter, visíveis a terceiros ou que alterem ambiente compartilhado exigem aprovação humana explícita conforme `AGENTS.md`.

Não use testes como alvo a ser burlado. Corrija a causa raiz. Se um teste parecer incorreto, pare e apresente evidência.

## Skills recomendadas

Use as skills do projeto quando o pedido corresponder:
- `/plan-issue`: análise READ_ONLY de uma Issue antes do BUILD.
- `/recover-worktree`: diagnóstico seguro antes de sincronizar worktree/branch com mudanças locais.
- `/implement-issue`: implementação controlada de uma Issue autorizada.
- `/verify-backend`: validação backend segura e econômica.
- `/security-review`: revisão de tenant/RBAC/autoria/auditoria e riscos.
- `/review-migration`: revisão READ_ONLY de migration Alembic e compatibilidade SQLite/PostgreSQL.
- `/review-pr`: revisão independente READ_ONLY de PR; nunca escreve na branch revisada.
- `/validacao-visual`: validação na tela real, em ambiente descartável e com conta sintética.
- `/handoff`: fechamento padronizado, incluindo impacto documental, sem inventar estado.

## Estado e memória

Não grave SHA, branch atual ou conclusão de fase como regra permanente. Consulte `docs/PROJECT_STATUS.md` como snapshot e confirme GitHub quando atualidade importar.

O auto memory deste projeto deve permanecer desativado na configuração compartilhada para reduzir risco de contexto obsoleto entre worktrees; conhecimento durável deve ser versionado.

---

# Guia técnico

Fonte dos fatos abaixo: `.github/workflows/ci.yml`, `docker-compose.yml`, `docker/`, `backend/requirements*.txt`, `frontend/package.json` e as configs de Vite/Playwright. Se divergirem, o arquivo vence este guia.

## Stack

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.11, FastAPI ≥0.115, Uvicorn, SQLAlchemy ≥2.0.36 **async** (`asyncpg` / `aiosqlite`), Alembic, Pydantic v2 + pydantic-settings, PyJWT, bcrypt |
| Banco | PostgreSQL 16 (piloto/homologação, motor que a regressão aprova) e SQLite (dev/testes descartáveis) |
| Frontend | React 18, TypeScript 5, Vite 6, React Router 7, Axios, Tailwind CSS 4 (`@tailwindcss/postcss`, config CSS-first em `src/index.css`), Radix UI + `class-variance-authority` + `tailwind-merge` (padrão shadcn), `lucide-react` |
| Testes | pytest + pytest-xdist (sem pytest-asyncio: a suíte usa `asyncio.run()`), Vitest 5 + Testing Library + jsdom, Playwright (Chromium) |
| Infra | Docker Compose: Caddy (edge/TLS) → backend + frontend (nginx); PostgreSQL em rede interna. Node 22 no CI |

Dependências Python são instaladas sempre com `-c constraints.txt` (conjunto fixado conhecido-verde).

## Rodar localmente

### Nativo (desenvolvimento)

Backend (`backend/`). Não há default para `DATABASE_URL`; aponte para um banco seu, **nunca** para `storage/app.db` ou `backend/storage/app.db` (a aplicação e o Alembic recusam).

```powershell
cd backend
pip install -r requirements-dev.txt -c constraints.txt
$env:ENVIRONMENT = 'development'
$env:DATABASE_URL = 'sqlite+aiosqlite:///./storage/dev.db'   # ou postgresql+asyncpg://...
$env:JWT_SECRET = '<32+ bytes aleatórios>'
alembic upgrade head
uvicorn src.main:app --reload --port 8000    # /api/health, /docs
```

Frontend (`frontend/`):

```powershell
cd frontend
npm ci
npm run dev        # http://localhost:5173; API em VITE_API_BASE_URL (default http://localhost:8000/api)
```

### Docker (desenvolvimento)

`docker-compose.dev.yml`: PostgreSQL descartável (`127.0.0.1:55432`), backend com `--reload` e Vite, tudo em loopback. Sempre com `-f`.

```powershell
$env:FACILPI_DEV_JWT_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
docker compose -f docker-compose.dev.yml up -d --build
docker compose -f docker-compose.dev.yml run --rm backend alembic upgrade head
```

### Docker (piloto)

`docker-compose.yml` é o stack do **piloto**, não um ambiente de dev: exige `.env` (modelo em `.env.example`) com `ENVIRONMENT`, `DATABASE_URL`, `JWT_SECRET`, `POSTGRES_*`, `PUBLIC_HOST`, `ACME_EMAIL`, e só publica 80/443 pelo Caddy. A imagem não migra sozinha. Siga `docs/RUNBOOK_PILOT.md`:

```powershell
docker compose up -d --build
docker compose run --rm backend alembic upgrade head
```

Bootstrap do operador da plataforma (uma vez, com `BOOTSTRAP_TOKEN` só no comando): ver runbook. Migrate em banco persistente exige autorização explícita (`AGENTS.md`).

## Testes (espelham o CI)

Backend (`backend/`):

```powershell
python -m pytest tests/test_<arquivo>.py -rs          # teste específico primeiro
python -m pytest -rs -n auto --dist loadgroup         # regressão completa (job SQLite)
```

- Job PostgreSQL do CI: PostgreSQL 16 descartável publicado em 55484/55485/55486, 8 databases `facilpi_*_test` e 11 variáveis `*_TEST_POSTGRES_URL` (mapa exato em `ci.yml`). Sem a variável, o teste roda só em SQLite — não é erro nem skip.
- CI também exige **um único head Alembic**.

Frontend (`frontend/`), na ordem do CI:

```powershell
npm run lint
npm run test                         # vitest run
npx tsc --noEmit -p tsconfig.json
npm run build
```

E2E (`frontend/`): `npx playwright install chromium` uma vez, depois `npx playwright test`. A config cria SQLite descartável em diretório temporário, semeia via `backend/tests/e2e_seed.py`, gera senha/JWT efêmeros e sobe backend (8000) + Vite (5173) sozinha. Use `E2E_PYTHON` se o Python não for `python`/`python3`.

## Regras técnicas críticas

- **SQLAlchemy só async**: `AsyncSession` via `get_db()` / `SessionLocal` (`backend/src/infrastructure/database.py`); nada de engine/sessão síncrona em código de aplicação.
- **Bancos protegidos**: `storage/app.db` e `backend/storage/app.db` são históricos, bloqueados em runtime por `infrastructure/db_guard.py` e nos testes por `tests/db_safety.py`. Testes usam só os guards/fixtures descartáveis existentes (`conftest.py`, `banco_modelo.py`); nunca contorne a validação de alvo.
- Testes que tocam PostgreSQL ficam no grupo xdist `postgresql` (serial); não quebre essa marcação.
- Migrations: incrementais em `backend/alembic/versions/` (`NNN_descricao.py`), nunca editar históricas; manter head único.
- Tenant, autoria e permissões vêm da sessão no backend; frontend nunca é fonte de verdade (detalhes em `.claude/rules/`).
- **UI**: reutilize os primitivos de `frontend/src/components/ui/` (button, card, dialog, dropdown-menu, input, feedback, states…) baseados em Radix + `cva`; combine classes com `cn()` de `src/lib/utils.ts`; use os tokens de cor do tema (`primary`, `brand`, `alerta`, `critico`, `muted`…) definidos em `src/index.css` em vez de cores soltas. Não há `tailwind.config` nem `components.json`: Tailwind 4 é configurado no CSS.
- Mobile-first, alvos de toque grandes, sem scroll horizontal em 360–1366px.
- Chamadas HTTP ficam em `src/services/` sobre o cliente de `services/api.ts`; não chamar Axios direto em páginas.

## Mapa de pastas

```
backend/
  src/main.py              app FastAPI, CORS, lifespan, rotas
  src/application/         casos de uso e routers por módulo (auth, security/RBAC, prontuario,
                           medicacao, pais, rotina, passagem, meu_plantao, alertas, dashboard,
                           portal_familia, auditoria, platform, schemas…)
  src/domain/              validadores de domínio
  src/infrastructure/      database.py (engine async), models.py (ORM), db_guard.py
  src/scripts/bootstrap.py bootstrap do operador da plataforma
  alembic/versions/        migrations sequenciais
  tests/                   pytest; conftest.py, db_safety.py, banco_modelo.py, e2e_seed.py
frontend/
  src/pages/               telas (Residentes, ResidenteProntuario, Medicacao, MeuPlantao, PassagemPlantao…)
  src/components/ui/       primitivos estilo shadcn
  src/components/<área>/   componentes por domínio (residente, plantao, alertas, equipe, portal…)
  src/services/            clientes da API por módulo
  src/context/             AuthContext, PermissoesContext
  src/hooks/, src/lib/, src/types/
  src/__tests__/           testes Vitest (setup.ts)
  e2e/                     specs Playwright (*.e2e.ts)
docker/                    Dockerfile.backend, Dockerfile.frontend, Caddyfile
docs/                      governança, arquitetura, regras de domínio, status, runbooks
.claude/                   rules por caminho, skills, hooks
```
