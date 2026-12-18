# Project Status — FacILPI

> Snapshot de referência para onboarding. Não é substituto da verificação do GitHub. Sempre confirme branch/Issue/PR/HEAD quando o estado atual for relevante.

## Base integrada de referência

A linha integrada do projeto é a `main` (antes era `fase-3b/funcionarios-usuarios-vinculos`, removida em 27/11/2026), com a cadeia Alembic chegando até a 044 (021–027 vieram da Central de Alertas e da Camada Operacional, Fases 1–5; 028 do estado "expirado sem registro", #132; 029 da autoria por usuário; 030 da saída do residente; 031 dos grants de medicação; 032 do percentual de refeição; 033 do estorno de dose; 034 da transição do `ilpi_admin`; 035 dos complementares; 036 do portal da família, #271; 037 da configuração do portal por ILPI, #303; 038 do encerramento de alerta pela saída do residente, #173; 039 da auditoria append-only, #337; 040 e 041 do estorno de avaliação, sinal vital e intercorrência, #339; 042 das alergias estruturadas, #344; 043 do alerta de alergia e duplicidade na prescrição, #345; 044 do escore calculado das escalas, #354). A 029 foi para a `main` na v0.6.0 (PR #160). Na homologação (Neon), a cadeia está em **044** desde 09/12/2026 às 01:33 UTC (`alembic current`), aplicada antes do merge do PR #357 com o backup `backup-pre-357` (mantido). Antes: a cadeia chegou à 043 em 05/12/2026; a 041 entrou em 04/12/2026 (backup `backup-pre-041`, mantido); a 042 (#344) e a 043 (#345) foram aplicadas manualmente em 05/12/2026, antes dos merges dos PRs #346 e #348, cada uma com backup próprio (`backup-pre-346` e `backup-pre-348`, apagados em 07/12/2026 após o fechamento da Sprint 1). A conferência de 04/12/2026 achou o banco em **036**, não na 038 registrada em 02/12/2026: o código publicado rodou 5 migrations à frente do banco sem ninguém notar. Desde o #342, `GET /api/health` responde 503 com `schema: atrasado` quando o banco está atrás do código (`docs/RUNBOOK_HOMOLOGACAO.md`). O estado pode avançar; consulte GitHub antes de iniciar trabalho.

## Capacidades integradas confirmadas na linha de referência

- Fundação FastAPI/SQLAlchemy/Alembic e frontend React/Vite/Tailwind.
- Autenticação/bootstrap e contexto de segurança.
- RBAC e perfis.
- Isolamento multi-tenant.
- Funcionários, usuários e vínculos.
- Residentes.
- Alergias estruturadas do residente (#344, migration 042).
- Alerta de alergia e duplicidade na prescrição, com confirmação justificada e registrada (#345, migration 043); a tela de Medicação mostra a anotação antiga de alergia quando não há registro estruturado (#349).
- Familiares/responsáveis.
- Documentos.
- Quarto/leito, ocupação, ausências e histórico.
- Avaliações.
- Escalas com escore calculado no servidor (#354, migration 044; tela por escala na #355): Katz, Lawton, Braden e Morse.
- Grau de dependência com histórico e confirmação humana.
- Sinais vitais.
- Intercorrências.
- Medicação: medicamento, prescrição, programação, dose prevista e administração.
- Plano de Cuidados/PAIS: plano, necessidades, metas e intervenções.
- Rotina assistencial: programação, ocorrência e execução.
- Central de Alertas e Pendências: projeção calculada a cada consulta, RBAC por origem, ID estável, natureza/prazo e localização mínima (021–023).
- Estado persistente do alerta: assumir, em atendimento, liberar; resolução só pela fonte (026).
- Escala operacional: áreas, turnos, plantão real e responsabilidade temporal append-only (024); escala planejada × plantão real, ausência, substituição simples e cobertura (025).
- Passagem de plantão persistida: resumo montado pelo servidor, observações curtas e recebimento com a situação atual da fonte (027).
- Meu Plantão como destino operacional do turno (área, residentes, prioridades, atividades, passagens a receber) e pós-login.
- Meu Plantão operacional (UX-00/UX-01, #138–#145): registro rápido de cuidado, visões por horário/cuidado/residente, filtros, seleção múltipla e registro em lote com persistência individual; local do residente (G3) e grau de dependência ativo (decisão C) na própria fila; horizonte de cuidados e doses renovado na leitura (G1, #139).
- Matriz de permissões clínicas/institucionais.
- Admissão ponta a ponta.
- Saída do residente (N2, #171, migration 030): óbito, transferência, desligamento e retorno à família, com estorno; regras em `docs/DOMAIN_RULES.md`. O estorno ainda não tem tela (só API).
- Situação do residente só pela Admissão e pela saída (M14, #172).
- Meu Plantão: "Passar plantão" como ação principal e confirmação ao encerrar, com atrasados e estado da passagem (M1, #176). Validação visual no celular pendente para a Onda 3.
- Destinos dos alertas com contexto do residente e do registro (M5, #177).
- Vincular funcionário a usuário de outra ILPI devolve o mesmo 404 de id inexistente (N4, #178).
- Cuidados programados criados e editados pela tela (M12, #185).
- Aba Resumo do residente (M4, #186) com os familiares do residente, filtrados no servidor (M13, #194).
- Medicação (migration 031, D1): Enfermagem e RT cadastram medicamento; desde o pós-QA E2.1 (migration 051) só o Médico prescreve, sem transcrição de receita externa (M10, #188). O cadastro no catálogo fica no topo da tela Medicação, fora da prescrição, para quem tem `medicamentos:criar` (Enfermagem, RT e Gestor); o Médico não cadastra (#462). Tela de medicação substitui o placeholder (M9, #192); a grade de doses ainda mostra o horário no fuso do navegador.
- Onda 3: N5 (PR #201), G5 aba Feitos/Expirados (PR #202), UX do Início e da fila (PR #203), G7 cuidado em outro horário até 24 h (PR #205).
- Onda 4: N6+N7 e CSP `img-src` (PR #209), N3 auditoria de acesso (PR #210), guard de 1 worker para o rate limit (PR #212), cookie HttpOnly + CSRF (#207, PR #216).
- Onda 5: tokens de tema (PR #215), cores fixas em tokens (PRs #221, #224, #229), React Router 7 (PR #218), E2E Playwright (PR #223).
- Percentual de refeição opcional 0/25/50/75/100 (D6, PR #220, migration 032).
- Estorno de dose pela tela só por Enfermagem e RT, com motivo (D2, #11, PR #226, migration 033).
- Escritas clínicas fora do `ilpi_admin` (D3 opção B, #15, PR #228, migration 034): relatório por ILPI, transição de 30 dias, bloqueio só da escrita clínica sem perfil clínico.
- Complementares D5: Configurações (PR #260), Auditoria (PR #263), Relatórios (PR #265); Agenda, Multidisciplinar por área, PIA, Farmácia e estoque e Financeiro básico de mensalidades (PR #272, migration 035). Portal da família entrou depois, em #271 (migration 036) e #303 (abaixo).
- Rotina da ILPI (UX-NAV-5, #302, PR #304, sem migration): tela `/rotina` com o mapa da rotina do turno (manhã 7h–13h, tarde 13h–19h, noite 19h–7h, no fuso da ILPI) de todos os residentes, via `GET /api/plantao/mapa`, projeção só de leitura sobre cuidados e doses. Exige `plantao:ler` e `residentes:ler`; doses só com `administracoes:ler`.
- Portal da família configurável por ILPI (#303, PR #305, migration 037): o portal e todas as categorias (remédios, alimentação, atividades, peso, recados, agenda, mensalidades) começam bloqueados; quem tem `portal_familia:publicar` liga e libera em Configurações. Cada acesso do familiar é auditado. Depois da 037, os portais liberados em #271 ficam desligados até a equipe ligar. Continuam pendentes de decisão: resumo escrito pela equipe, pressão "na meta" (exige meta clínica), água, sono/humor/dor, visita e mensagens (#303 segue aberta).
- Gráficos do Início (#275, PR #276, sem migration): pendências das próximas 12 horas por origem (colunas na hora cheia) e intercorrências por semana (8 ou 12 semanas, no fuso da ILPI) via `GET /api/dashboard/intercorrencias-semanais`, que exige `intercorrencias:ler` e conta pela data do evento em qualquer situação.
- CI mais rápido (#184): o job SQLite caiu de cerca de 29 para cerca de 4 min.
- Infraestrutura de testes backend protegida contra uso do banco oficial.

## Estado funcional importante

### Prontuário longitudinal
As Issues do D.4 (#21 backend, #27 frontend) estão fechadas. O contrato aprovado o trata como projeção read-only de fatos oficiais, não como nova tabela genérica de eventos. O PLAN do M20 (20/10/2026) confirmou a aderência ao contrato (paginação por cursor no SQL, um evento por transição, estornos e substituições visíveis). A Passagem de Plantão não entra no prontuário. N1 (#169): cada evento traz `autor_id` (UUID ou nulo) e `autor_nome` resolvido no servidor, com o nome em texto como fallback antes da 029; só o PAIS tem link de tela (`/plano/:id`), as demais origens vêm sem link. Follow-ups: #163, #164, #165 e #166.

### Sprint 1 — Segurança medicamentosa (fechada em 07/12/2026)
Hardening do gap 4 de `docs/AUDITORIA_GAP.md`: **o sistema avisa, a pessoa decide e a decisão fica registrada**. Nenhuma decisão clínica automática. Regras em `docs/DOMAIN_RULES.md` (seção Medicação).

| Issue | PR | O que entrou |
|---|---|---|
| #344 | #346, #347 | Alergias estruturadas do residente (migration 042): fonte oficial única, chaves `alergias:*`, sem edição destrutiva (inativar com motivo e registrar de novo). O texto livre `residentes.alergias` ficou congelado: só leitura, exibido como "anotação anterior". O `ilpi_admin` lê alergias. |
| #345 | #348 | Ativação e substituição da prescrição conferem o medicamento contra as alergias ativas (nome e princípio ativo, normalizados), contra a anotação antiga quando não há registro estruturado e contra prescrições ativas ou suspensas do residente (duplicidade). Havendo alerta, a resposta é 409 `MEDICACAO_ALERTA_PENDENTE`, e só segue com confirmação e justificativa de quem tem `prescricoes:confirmar_alerta` (Enfermagem, Médico e RT; migration 043). A confirmação fica em `prescricao_alertas`, append-only, e é auditada. O cadastro rápido de medicamento pede princípio ativo. |
| #349 | #350 | Topo da Medicação mostra a anotação antiga de alergia; o aviso de rascunho some quando ele deixa de ser rascunho. |
| #351 | #352 | E2E do fluxo crítico deixou de depender do relógio: confere a dose registrada, não a contagem da fila de −24 h/+24 h. |

Validação: CI completo nos quatro jobs em cada PR, e validação visual do #345 em ambiente local descartável com contas sintéticas (alergia, sem alerta, duplicidade, anotação antiga e perfil sem permissão de confirmar).

Limitações declaradas na tela e fora desta sprint: classe e reatividade cruzada (ex.: penicilinas e amoxicilina), interações medicamentosas, SOS/PRN, aviso na hora da administração da dose (Meu Plantão), confirmação por segunda pessoa, banco nacional de fármacos e migração automática do texto antigo. Medicamentos cadastrados só com nome casam apenas pelo nome.

### Sprint 2 — Escalas com escore automático (fechada em 09/12/2026)
Resolve o risco 5 de `docs/AUDITORIA_GAP.md` ("escore das escalas digitado pelo cliente"). Regras em `docs/DOMAIN_RULES.md` (seção Avaliações e grau de dependência).

| Issue | PR | O que entrou |
|---|---|---|
| #354 | #357 | Catálogo versionado no código (`backend/src/application/escalas.py`): Katz, Lawton, Braden e Morse. Para escala do catálogo (`instrumento_codigo`), o cliente envia só as respostas; o servidor exige todos os itens e calcula `pontuacao` e `classificacao`. Pontuação ou classificação enviadas junto → 422 `AVALIACAO_ESCORE_CALCULADO`; item ou opção inválidos → 422 `AVALIACAO_RESPOSTAS_INVALIDAS`. Migration 044: `instrumento_codigo`, `instrumento_versao` e `escore_origem` (`calculado` ou `informado`); o histórico ficou `informado`, sem recálculo. `tipo` e `instrumento` canônicos no padrão já gravado na homologação; admissão e alertas ligam o nome antigo ao instrumento sem reescrever o histórico. O substituto do estorno passa pela mesma regra. `GET /api/avaliacoes/instrumentos` serve o catálogo. |
| #355 | #359 | Tela por escala, com um item por vez no celular, prévia rotulada como prévia (o valor gravado é o do servidor) e a origem da pontuação ("calculada" ou "informada") na lista e no detalhe. A avaliação livre continua como "Outra avaliação (registro livre)". |

Validação: CI 4/4 em cada PR e validação visual em ambiente local descartável com conta sintética, nas duas Issues (inclusive 360 px e 1366 px na #355). Pontos e faixas das quatro escalas foram conferidos e marcados como aprovados na folha do RT; os campos de nome do RT e data do parecer ficaram em branco. A faixa 25–44 da Morse é "Risco médio".

Fora desta sprint: Katz → sugestão de grau de dependência (#356, depende do RT; o grau segue confirmado por uma pessoa), MEEM e MNA (licença), GDS e Tinetti. Avaliação livre (sem `instrumento_codigo`) segue aceita com pontuação informada, marcada como `informado`, mesmo que o texto do instrumento seja o de uma escala do catálogo.

### Camada Operacional (Fases 1–5 integradas)
Fluxo diário completo: inicia plantão → área/residentes → prioridades/atividades → assume → resolve na origem → a fonte encerra → passagem → próximo turno confirma. Regras em `docs/DOMAIN_RULES.md`; visão e Fases 6–14 (fora do ciclo, sem design técnico) em `docs/ROADMAP.md`.

Decisões de produto aplicadas e publicadas (homologação técnica das Fases 1–5 concluída: apta para Produto/UX/UI):
- **#131 (PR #134):** alerta de dose e doses previstas (Central, Meu Plantão, passagem) só com permissão de medicação (`administracoes:ler`); `plantao:ler` sozinho não concede — cuidador e Administrador da ILPI não veem dose.
- **#132 (PR #133, migration 028):** cuidado/dose que sai da janela de 24 h sem registro encerra o estado do alerta como `expirado` (encerramento `janela`), nunca como "resolvido pela fonte".

As migrations 021–028 precisam ser aplicadas em ordem em qualquer ambiente persistente — decisão humana, nunca automática; no ambiente de homologação publicado a cadeia está em 028 (aplicada antes do deploy do #133).

### Meu Plantão — UX-01
Integrado (#139–#145): G1, G3, registro rápido (Realizado / Recusado / Não realizado, motivo obrigatório nas exceções), três visões e filtros, fila padrão a partir de 24 h atrás (atrasados visíveis), seleção múltipla, registro em lote (uma execução e uma auditoria por cuidado; "Marcar até 1 h" no atalho de grupo), cards compactos com foto/iniciais, Emergência (abre o prontuário), título com o nome do funcionário e grau ativo na fila para quem tem `plantao:ler` (o histórico do grau continua exigindo `grau_dependencia:ler`). Regras em `docs/DOMAIN_RULES.md`.

Também integrado: ditado por voz no aparelho (UX-01D, #144). Correção de registros (UX-01F, decisão A): Enfermagem, RT e administrador corrigem via estorno com `execucoes:corrigir` no próprio Meu Plantão; cuidador registra mas não corrige; sem exclusão; só cuidados — confirme no GitHub se o PR já foi integrado. G4 (PR #220), G5 (PR #202) e G7 (PR #205) foram integrados.

### Auditoria geral (11/10/2026) — decisões e riscos conhecidos
- **Situação do residente:** fora do contrato de escrita desde o M14 (#172): o cadastro nasce "Em admissao", só a Admissão ativa e só a saída (N2, #171) tira de "Ativo"; `situacao`/`data_admissao` enviados no cadastro ou na edição genéricos são ignorados.
- **Autoria por FK:** integrada em avaliações, sinais vitais e intercorrências (029, PR #158); o nome em texto segue como foto. A exibição legível no prontuário é o N1.
- **`ilpi_admin`:** escritas clínicas retiradas com transição de 30 dias (D3, PR #228, migration 034).
- **Borda (SEC-02):** o IP real do cliente já chega ao backend atrás do Caddy (`FORWARDED_ALLOW_IPS` restrito à rede `edge_api`, ENV-1/HIGH-1), e o uvicorn roda com 1 worker — o rate limit de login em memória vale para o processo inteiro; com mais workers ele precisaria de armazenamento compartilhado. A CSP está no `docker/Caddyfile`, medida contra o build de produção. Desde o #207 o access token vai em cookie HttpOnly `SameSite=Strict` (mesma origem: Caddy na VPS, rewrite de `/api/*` no Render), com CSRF double-submit (`csrf_token` + `X-CSRF-Token`) e logout que revoga a família e apaga os cookies; o `localStorage` guarda só as claims, sem assinatura. O Bearer continua aceito na transição.
- **Dependências:** vulnerabilidades restantes do `npm audit` exigem Tailwind 4 (React Router 7 integrado no PR #218).
- **Branches:** até novembro de 2026 a `fase-3b` era a linha integrada e a `main` avançava por PRs de promoção (#155, #160, #256, #261, #274, #280). Desde 23/11/2026 (PR #307) os PRs vão direto para a `main`; a `fase-3b` foi removida em 27/11/2026, sem nenhum commit fora da `main`. Como a homologação publica a `main` automaticamente, todo merge na `main` vai para o ar (`docs/RUNBOOK_HOMOLOGACAO.md`).

- **Alerta de quem saiu:** desde o #173 (migration 038, PR #326), o estado aberto de um alerta de residente que saiu encerra como `encerrado`/`saida`, e não mais como "resolvido pela fonte". A 038 foi registrada como aplicada no Neon antes do merge (D4), mas só entrou em 04/12/2026 (ver acima).

### Critério de merge na `main` (decisão D4, revista em 01/12/2026)
Com o merge direto na `main`, o D4 vale **por PR que publica**, conforme o que o PR muda (Opção A, escolhida pelo responsável em 01/12/2026):

| PR | Exige |
|---|---|
| Só `docs/`, `prototypes/` ou CI (não publica) | jobs de CI verdes e aprovação explícita do responsável para o merge |
| Muda `backend/` ou `frontend/`, sem migration | o mesmo e, depois do merge, conferir o deploy (`/api/health` e o commit `live` no Render) |
| Traz migration | o mesmo e, **antes do merge**, backup da `production` no Neon e migration aplicada em ordem, por decisão humana (`alembic current` = head) |

- A homologação com contas sintéticas é feita **depois do merge**, quando o PR muda telas ou regras: não há ambiente por PR, e a homologação publica a `main`. Se falhar, a correção é reverter o merge, que também publica sozinho.
- Tag anotada só quando o responsável declarar uma versão (por exemplo, no fim de uma onda), não a cada PR.
- O passo a passo está em `docs/RUNBOOK_HOMOLOGACAO.md`.

Até 23/11/2026, o D4 (20/10/2026) valia para o PR de promoção `fase-3b` → `main`, e exigia: os jobs de CI verdes; homologação com contas sintéticas; migrations aplicadas em ordem na homologação, por decisão humana; e aprovação explícita do responsável no PR de promoção.

### Pendências registradas (03/11/2026)
- ~~Neon: aplicar as migrations 029 a 034 em ordem~~ — feito. Em 04/12/2026 o Neon estava na 036 (não na 038 registrada antes) e recebeu 037–041; em 05/12/2026 recebeu 042 e 043, e em 09/12/2026 a 044. Em 15/12/2026 estava na 047 e recebeu 048–058 (pós-QA, Etapas 1 a 4, PRs #375 a #416), com backup `backup-pre-048`; está na 058. A 059 (#417) vai antes do merge do PR dela.
- ~~Render: configurar o rewrite de `/api/*` e o `VITE_API_BASE_URL`~~ — o rewrite está ativo: `GET https://facilpi-web.onrender.com/api/health` responde 200 (02/12/2026). O `VITE_API_BASE_URL` não foi conferido.
- Follow-ups: #164, #165, #166, fuso horário da grade de doses (M9), UUID em `Documentos.tsx`, validação visual do M1 e do M5. Resolvidos em 12/2026: #163, #173 e a tela de estorno da saída (#308).
- Ordem dos complementares (D5) em `docs/ROADMAP.md` §20.
- ~~Homologação: aplicar as migrations 036 e 037 em ordem~~ — a 037 só entrou em 04/12/2026, com 038–041. A 037 deixou os portais de #271 desligados até a equipe ligar em Configurações.

### Passagem de Plantão
Persistida desde a Fase 4 (027) como registro do que foi comunicado, não fonte clínica: consome fontes oficiais/projeções sem duplicá-las. Não integra o Prontuário longitudinal (decisão do M20).

### Frontend
Existe frontend funcional, mas a consolidação visual/mobile-first definitiva ainda é uma etapa posterior ao hardening do núcleo operacional. Não iniciar redesign amplo dentro de uma Issue backend.

### Backup, cópia off-host e disaster recovery
```
OFF_HOST_COPY              = VERIFIED
OFF_HOST_RECOVERY_CHAIN    = VERIFIED
POSTGRES_DISASTER_RESTORE  = VERIFIED
DISASTER_RECOVERY_OFF_HOST = VERIFIED
BACKUP_DR                  = CLOSED
READY_FOR_VPS              = YES
```

Provado de ponta a ponta com dados **sintéticos**, com o ambiente de origem destruído no meio do ensaio: `pg_dump -Fc` real → `age` → Backblaze B2 com Object Lock COMPLIANCE → verificação independente por credencial read-only separada → destruição da origem (containers e volumes em zero, payload local apagado) → recuperação **exclusivamente** off-host → `pg_restore` em PostgreSQL novo → validação pela aplicação: contagens iguais à linha de base, SHA-256 do anexo conferido contra `documentos.arquivo_hash`, download autenticado íntegro e token do ambiente anterior rejeitado.

Ferramental: `ops/backup.sh`, `ops/restore.sh`, `ops/offhost_upload.sh`, `ops/offhost_verify.sh`, `ops/offhost_fetch.sh` e `ops/drill/*`, com suíte dirigida em `ops/offhost_test.sh`. Operação e custódia em `docs/RUNBOOK_BACKUP_RESTORE.md` e `docs/RUNBOOK_OFFHOST.md`.

Pendências conhecidas desta frente, **nenhuma bloqueando a VPS**: lifecycle rule do bucket (GATE-5), instalação na VPS (GATE-7) e os testes negativos de `DeleteObject` do GATE-6, não executados porque DELETE permaneceu proibido em todos os gates.

### CI / cloud / produção
O CI do GitHub Actions está configurado e é a validação integrada autoritativa: quatro jobs — `Frontend (testes, TypeScript, build)`, `Backend (SQLite)`, `Backend (PostgreSQL)` e `E2E (Playwright, Chromium)`. Existe uma homologação publicada (`docs/RUNBOOK_HOMOLOGACAO.md`): API e frontend no Render, publicados automaticamente **a partir da `main`** (desde 16/10/2026; antes publicavam a `fase-3b`), banco PostgreSQL no Neon (cadeia em 044 desde 09/12/2026). A `v0.5.0` (`aa2bd10`) foi a primeira versão promovida, e a v0.6.0 veio pelo PR #160 (sem release publicada no GitHub); o frontend publicado tem os cabeçalhos de segurança do SEC-02. Produção não está configurada; a VPS com o `docker-compose.yml` (Caddy + PostgreSQL próprio, `docs/RUNBOOK_PILOT.md`) é a frente seguinte. Verifique a situação atual antes de qualquer ação operacional.

```
FEATURE_FREEZE = ACTIVE
PILOT_GO       = NOT_EVALUATED
REAL_DATA      = BLOCKED
```

## Documentos históricos

`Project.md`, `Prompt.txt`, `README.md` e `config/*.md` foram criados na fase inicial e podem conter arquitetura ou instruções superadas. Use-os como referência histórica/parcial. Em conflito, prevalecem GitHub/código integrado, documentação atual em `docs/` e decisões posteriores registradas.

## Banco oficial

O projeto possui proteção explícita para que testes automatizados não utilizem bancos persistentes oficiais. Antes de qualquer teste ou migração, confirme os guards/fixtures atuais e o alvo de banco. Nunca trate um caminho de banco como descartável apenas pelo nome.

## Como atualizar este arquivo

Atualize somente em Issue de governança/documentação ou junto de uma mudança cujo escopo explicitamente inclua documentação de status. Registre fatos integrados, não relatórios ainda não mergeados. Evite transformar SHA temporário em regra permanente.
