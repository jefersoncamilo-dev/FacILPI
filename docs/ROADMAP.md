# Roadmap — FacILPI

> Macro atual de referência. O GitHub continua sendo a fonte oficial de estado. Não trate itens planejados como concluídos.

## 1. Fundação e segurança — integrada

Base técnica, autenticação, identidade, tenant, RBAC, auditoria e vínculos institucionais.

## 2. Cadastros seguros — integrada

Residentes, familiares, documentos, quarto/leito, ocupações e ausências com isolamento tenant e histórico.

## 3. Núcleo clínico/assistencial — integrado

Avaliações, grau de dependência, sinais vitais, intercorrências e medicação.

## 4. PAIS e rotina assistencial — integrada

Plano de Cuidados/PAIS, necessidades, metas, intervenções, programação, ocorrências, execuções e projeção inicial de Meu Plantão.

## 5. Matriz institucional de permissões — integrada

Perfis clínicos/institucionais explícitos. Profissão não concede permissão automaticamente. Platform Superuser não recebe acesso clínico implícito.

## 6. Admissão ponta a ponta — integrada

Fluxo próprio de Admissão ligado às fontes oficiais de Residente, documentos, avaliações, quarto/leito e PAIS.

## 7. D.4 — Prontuário longitudinal — integrado

Projeção read-only das fontes oficiais, sem tabela duplicadora (#21 backend, #27 frontend). O PLAN do M20 (20/10/2026) confirmou aderência ao contrato: cursor keyset no SQL, um evento por transição de prescrição, estorno e substituição visíveis, tenant da sessão e RBAC por origem; CI verde no commit `6328994`.

Decisão: a Passagem de Plantão não entra no prontuário.

Follow-ups: N1 (autoria legível e links das origens para a tela), #163 (cursor com `data` nula em avaliações e sinais vitais), #164 (documentos), #165 (conclusão da admissão) e #166 (vínculos de familiares).

## 8. D.5 — Passagem de Plantão

Entregue fora da ordem original, antes do D.4: usa fatos oficiais e contexto operacional sem criar fonte clínica paralela.

A passagem persistida (encerramento, itens, recebimento) passou a ser a **Fase 4 da Camada Operacional** (seção 16). A UX-09 atual continua como prévia ao vivo.

## 9. Hardening integrado do núcleo

Validar fluxos de ponta a ponta entre:

`Residente → Admissão → PAIS → Rotina → Medicação → Intercorrências → Prontuário → Meu Plantão → Passagem de Plantão`

Resolver inconsistências reais em Issues separadas. Não expandir módulos só para aproveitar contexto.

## 10. Decisão sobre planos históricos pendentes

Revisar formalmente artefatos de PLAN antigos/locais, incluindo o plano C2A conhecido, e converter apenas decisões ainda válidas em Issues aprovadas. Não implementar automaticamente conteúdo de arquivo de PLAN.

## 11. Frontend mobile-first consolidado

Reorganizar UX com Residente no centro, menos ruído visual, poucas cores, ações operacionais claras, acessibilidade e paridade funcional entre celular/tablet/desktop.

## 12. Integração frontend ↔ backend

Fechar contratos reais de API, estados, erros, RBAC e fluxos operacionais sem mocks permanentes.

## 13. E2E e homologação

Cobrir fluxos críticos, regressões cross-tenant, perfis, autoria, medicação, PAIS, rotina, Admissão, Prontuário e Passagem.

## 14. CI, cloud e produção

O CI (GitHub Actions: frontend, backend SQLite e PostgreSQL) já existe e é a validação integrada autoritativa. Ambiente cloud/homologação e produção seguem pendentes; a VPS é a próxima frente. Deploy crítico exige aprovação humana, backup/rollback e validação do ambiente.

## 15. Módulos complementares

Estoque, financeiro, portal da família, agenda ampliada, relatórios e outras frentes entram conforme prioridade operacional. Não inseri-los silenciosamente dentro de Issues do núcleo. Alertas avançados passaram a fazer parte da Camada Operacional (seções 16 e 17).

## 16. Camada Operacional — ciclo atual: Fases 1–5

Registrada em 28/09 (#115). **Status: Fases 1–5 integradas** (migrations 021–028); homologação técnica concluída. Confirme no GitHub antes de assumir o estado de uma fase. Ciclo autorizado em 28/09; o D.4 (seção 7) foi integrado à parte e não é substituído por este ciclo.

Objetivo do ciclo: o primeiro fluxo operacional diário completo.

`profissional inicia plantão → FacILPI identifica sua área e residentes → apresenta prioridades, atividades e alertas → profissional assume uma situação → atua no módulo de origem → a fonte resolve o alerta → o que continuar aberto entra na passagem de plantão → o próximo turno recebe e confirma`

### Princípios (valem para todas as fases)

- **Alerta não é notificação genérica.** Auditoria registra acontecimentos; alerta destaca o que exige ação, atenção, acompanhamento, resolução ou continuidade entre turnos. Nem toda alteração vira alerta.
- **Resolução automática pela fonte.** Se a fonte deixa de estar pendente (ex.: avaliação realizada), o alerta deixa de existir. Ninguém precisa voltar à Central só para clicar "resolvido".
- **Resolver na origem.** A Central não duplica módulos: cada item leva ao módulo que resolve ("Realizar avaliação", "Abrir PAIS", "Ver intercorrência").
- **RBAC por origem.** Um alerta é visível com `alertas:ler` **mais** a leitura do módulo de origem. `alertas:ler` sozinho não mostra todos os alertas da instituição.
- **RBAC ≠ responsabilidade operacional.** RBAC responde "o que este usuário pode acessar"; responsabilidade responde "pelo que este profissional responde neste plantão". Responsabilidade nunca concede acesso.
- **Sistema informa, profissional decide.** Sem diagnóstico automático, recomendação clínica inventada, faixa clínica arbitrária ou decisão automática de conduta.

### Regras arquiteturais

1. **ID estável do alerta.** O ID é determinístico: `regra:referência[:contexto]`. A referência é o identificador estável da entidade de origem (documento, intercorrência, plano, residente…); o contexto só entra quando a mesma entidade pode originar situações distintas (ex.: etapa da admissão parada). Texto livre da fonte que identifica a situação entra como hash curto — se a fonte muda esse texto, é outra situação. Nunca entram componentes voláteis (horário atual, posição na lista, contagem). Recalcular a projeção não muda o ID. A Fase 3 associa o estado operacional ao ID **por episódio**: quando a projeção deixa de gerar o ID, o estado aberto é encerrado; se a mesma situação voltar a existir depois (mesmo ID), começa como novo, sem herdar "assumido" do episódio anterior.
2. **Temporalidade da responsabilidade.** Responsabilidade operacional tem vigência (`inicio_em`, `fim_em`) e é append-only: a única alteração permitida numa vigência é gravar `fim_em` uma vez (de vazio para um instante); trocar o responsável encerra a vigência anterior e abre outra, nunca reescreve a anterior. Mais de um profissional pode responder pela mesma área ao mesmo tempo; o mesmo profissional não tem duas vigências abertas para a mesma área. Eventos não copiam o nome do responsável: "quem respondia no instante T" é sempre consultado pela vigência (`inicio_em ≤ T < fim_em`), fonte única. Ex.: evento às 14:10 com Ana responsável desde 07:00; Juliana assume a área às 15:00 → o histórico do evento das 14:10 continua mostrando Ana.

### Fase 1 — Alertas e Pendências (PR 1A backend, PR 1B frontend)

- `alertas:ler` para cuidador, enfermagem, médico, responsável técnico e administrativo (migration 023; templates + clones institucionais; sem `platform_superuser`).
- Localização operacional mínima no item (`unidade`, `quarto`, `leito`, `local`), sem exigir `quartos_leitos:ler` e sem conceder acesso ao módulo.
- `natureza` separada de `gravidade` (domínio `alerta | pendencia | informativo | atividade`; nesta fase só `alerta` e `pendencia`). Contagem por natureza.
- Contrato de tempo: `desde` (origem da situação), `prazo` (vencimento real, só quando o domínio fornece), `gerado_em` (metadado da resposta); "agora" é só referência de apresentação do frontend.
- Ordenação determinística: gravidade → alertas antes de pendências → mais atrasado/antigo → ID estável.
- Página "Alertas e Pendências" (Todos, Críticos, Atenção, Pendências; "Prioridade agora"), card que responde o quê/com quem/onde/quando/o que fazer, sino como triagem rápida (mesmo endpoint, até 5 itens, ~60 s), Alertas na navegação inferior mobile.
- **Concluída quando:** cuidador vê só origens autorizadas; enfermagem conforme matriz; gestor preservado; local, tempo, prazo e natureza corretos; sino e Central consistentes; mobile funcional; resolver na origem e resolução automática preservados; tenant isolation confirmada; regressão do gate, build e CI verdes; homologação com contas sintéticas (cuidador, enfermagem, gestor).

### Fase 2 — Escala, plantão e responsabilidade (PR 2A estrutura, PR 2B escala × real)

- 2A: áreas operacionais flexíveis (ala, setor, unidade, grupo — `QuartoLeito.unidade` não é tratada automaticamente como ala), vínculo temporal área ↔ leito, turnos, plantão real (início/fim) e responsabilidade temporal (funcionário, plantão, área, início, fim).
- 2B: escala planejada × plantão real — previsto, presente/efetivo, ausência, substituição simples e cobertura.
- Não é RH: sem folha, ponto, banco de horas ou cálculo salarial.
- **Concluída quando:** escala planejada e plantão real existem; profissional associado a área; ausência e substituição simples funcionam; responsabilidade independente do RBAC; temporalidade correta; tenant isolation; testes focados e gate verdes.

### Fase 3 — Estado persistente do alerta

- Fonte determina se a situação existe → projeção gera o alerta → estado registra o que a equipe fez. Nunca duas fontes concorrentes de verdade.
- Ciclo `novo → assumido → em atendimento → resolvido`, com `assumido_por`, `assumido_em`, `em_atendimento_em`, `resolvido_em`, ligado ao ID estável. A equipe vê "Em atendimento por …".
- A resolução continua vindo da fonte: quando a projeção deixa de gerar o alerta, o estado é encerrado de forma coerente e auditada, sem clique manual.
- **Concluída quando:** alerta pode ser assumido; equipe vê quem assumiu; estado persiste com histórico e auditoria; resolução pela fonte continua; cross-tenant preservado; regressão proporcional verde.

### Fase 4 — Passagem de plantão

- Evolui a UX-09. Parte automática só com dados reais existentes (intercorrências abertas, alertas, pendências, atividades não concluídas, ausências…) + observação manual curta e contextual (categoria, residente opcional, texto curto), sem virar prontuário paralelo.
- O próximo plantão visualiza, identifica o que veio do turno anterior (com a situação atual da fonte) e confirma o recebimento. Auditoria de quem passou/quando e quem recebeu/quando.
- **Concluída quando:** encerramento gera resumo; pendências abertas seguem para o próximo turno; próximo turno visualiza e confirma; histórico/auditoria corretos; testes verdes.

### Fase 5 — Meu Plantão

- Principal destino operacional após o login quando há plantão ativo; o gestor mantém o dashboard institucional. Nenhum acesso legítimo é removido.
- Turno, área, residentes sob responsabilidade, prioridades, atividades atuais e próximas, residentes em atenção, alertas e pendências — filtrados por tenant, RBAC e responsabilidade. Ações levam ao módulo de origem, sem formulários duplicados.
- **Concluída quando:** usuário identifica plantão atual, área, residentes, prioridades, atividades e alertas; acessa a origem; gestor mantém visão ampla; tenant/RBAC corretos; testes verdes.

### Critério final do ciclo 1–5

Demonstrar, com contas e residentes sintéticos: login → plantão ativo identificado → área → residentes sob responsabilidade → prioridades → atividades → alertas autorizados → situação relevante gera alerta → profissional assume → equipe vê quem assumiu → profissional atua no módulo de origem → fonte deixa de gerar alerta → estado encerrado → o que segue aberto entra na passagem → próximo plantão visualiza → próximo plantão confirma recebimento.

### Fora do ciclo atual

Push notification, vibração, som, WebSocket/tempo real avançado, painel de TV, escalonamento automático, faixas clínicas configuráveis, indicadores avançados, motor de regras configurável, IA/predição, equipamentos/manutenção, folha de pagamento, ponto, banco de horas e RH completo. Necessidades desse tipo que aparecerem durante o ciclo são registradas como evolução futura.

## 17. Camada Operacional — Fases 6–14 (FORA DO CICLO ATUAL)

Somente direção de produto. Nenhuma destas fases tem design técnico, migration, tabela ou implementação aprovados; **cada uma exige PLAN READ_ONLY próprio antes de qualquer BUILD**, e o escopo pode mudar nesse PLAN.

- **Fase 6 — Tempo real e dispositivos.** Push notifications, badge, vibração, som, atualização em tempo real e suporte a smartphone/tablet.
- **Fase 7 — Escalonamento.** Alertas não assumidos, tempos-limite, encaminhamento progressivo ao próximo responsável/enfermagem/coordenação.
- **Fase 8 — Cobertura avançada do plantão.** Faltas, trocas, substituições temporárias e redistribuição de responsabilidades/cobertura. Não é RH, folha, ponto ou banco de horas. (A Fase 2B entrega apenas ausência, substituição simples e cobertura básica.)
- **Fase 9 — Painel operacional.** Visão em tempo real da instituição/posto: plantão atual, áreas, alertas, pendências, residentes em atenção e situação operacional; possibilidade futura de painel/TV respeitando privacidade.
- **Fase 10 — Indicadores operacionais e gerenciais.** Tempos de resposta/resolução, alertas não assumidos/escalonados, pendências transferidas, atividades atrasadas, intercorrências, ausências, substituições e análises por ala/turno/período.
- **Fase 11 — Regras configuráveis.** Prioridade, destinatários, antecedência, canais, regras operacionais e, quando aplicável, parâmetros clínicos definidos pela ILPI/Responsável Técnico. O FacILPI nunca inventa faixas clínicas.
- **Fase 12 — Checklists e comunicação contextual.** Checklists configuráveis de início/fim de plantão e mensagens/observações vinculadas a residente, área ou turno, sem criar prontuário paralelo ou "WhatsApp interno".
- **Fase 13 — Equipamentos, manutenção e contingência.** Equipamentos, inspeções/manutenções, indisponibilidades operacionais e procedimentos de contingência para falha de internet, servidor ou dispositivo.
- **Fase 14 — Automação e detecção de padrões.** Organização, sumarização, priorização e identificação de padrões sobre dados existentes. Sem diagnóstico automático, decisão clínica ou predição não validada.

**RH completo** — folha, ponto e banco de horas — permanece fora das 14 fases e fora do escopo do FacILPI neste ciclo.

## 18. Mapa do FacILPI — Ondas 0 e 1 integradas (20–24/10/2026)

Exceção ao FEATURE_FREEZE dada pelo responsável em 20/10/2026, só para os itens destas ondas. Todos os PRs entraram na `fase-3b` com os três jobs de CI verdes.

- **Onda 0 (governança e prontuário):** M19 (#161, PR #162), M20 (#167, PR #168), N1 (#169, PR #170).
- **Onda 1 (núcleo):** N2 saída do residente (#171, PR #174, migration 030), M14 situação fora da escrita (#172, PR #175), M1 Passar plantão (#176, PR #181), M5 destinos dos alertas (#177, PR #180), N4 404 uniforme (#178, PR #179).
- **Follow-ups abertos:** #163 (cursor com `data` nula), #164 (documentos no prontuário), #165 (conclusão da admissão), #166 (familiares), #173 (encerramento `saida` dos alertas), validação visual do M1 (Onda 3), tela de estorno da saída.
- **Homologação:** 029 e 030 aplicadas em ordem no Neon só por decisão humana.
- **Ondas 2–8:** somente PLAN até nova autorização (a Onda 2 foi autorizada depois; ver §19). Dependem das decisões D1 (medicação/receita), D2 (estorno de dose), D3 (transição do `ilpi_admin`), D5 (ordem dos complementares), D6 (percentual de refeição) e da identidade visual.

## 19. Mapa do FacILPI — Onda 2 integrada (27–29/10/2026)

Exceção ao FEATURE_FREEZE dada pelo responsável em 27/10/2026, só para os itens desta onda, com a decisão D1 (Enfermagem e RT cadastram medicamento e transcrevem receita; o Médico mantém prescrever). Todos os PRs entraram na `fase-3b` com os três jobs de CI verdes.

- **Onda 2:** M12 cuidados programados pela tela (#185, PR #189), M4 aba Resumo (#186, PR #190), M10 grants de medicação (#188, PR #191, migration 031), M9 tela de medicação (#192, PR #193), M13 familiares do residente (#194, PR #195, com filtro no backend autorizado).
- **CI:** #184 (PR #187), job SQLite de cerca de 29 para cerca de 4 min.
- **Follow-ups novos:** fuso horário da grade de doses (M9).
- **Homologação:** 029, 030 e 031 aplicadas em ordem no Neon só por decisão humana.
- **Ondas 3–8:** somente PLAN até nova autorização. Pendentes D2, D3, D5, D6 e a identidade visual.

## 20. Mapa do FacILPI — Ondas 3, 4 e 5 integradas (29/10–03/11/2026)

Exceção ao FEATURE_FREEZE dada pelo responsável, só para os itens destas ondas e das decisões abaixo, com fluxo em lote e merge com o CI verde. Todos os PRs entraram na `fase-3b`.

- **Onda 3:** N5 domínio fechado de `DocumentoUpdate.situacao` (PR #201), G5 aba Feitos/Expirados do Meu Plantão (PR #202), UX do Início, origem antes de Assumir, janela da fila e rotas Placeholder (PR #203), G7 cuidado em outro horário, até 24 h (PR #205).
- **Onda 4 (segurança):** N6+N7 ausências/escala clínicas e CSP `img-src` restrita (PR #209), N3 auditoria de acesso (PR #210), guard de boot do rate limit em memória com 1 worker (#211, PR #212), JWT em cookie HttpOnly + CSRF com Bearer na transição (#207, PR #216; na homologação depende do rewrite de `/api/*` no Render).
- **Onda 5 (UX e frontend):** tokens de tema, vidro + aurora e plano B (#213, PR #215), cores fixas viradas tokens (#217, PRs #221, #224 e #229), React Router 7 (#214, PR #218), E2E Playwright do fluxo crítico e cross-tenant 404 (#222, PR #223). O grupo A (#230, PR #231) ainda não foi integrado.
- **Decisões aplicadas:** D6 percentual de refeição opcional 0/25/50/75/100 (G4, PR #220, migration 032); D2 estorno de dose pela tela só por Enfermagem e RT, com motivo (#11, PR #226, migration 033); D3 opção B — escritas clínicas fora do `ilpi_admin`, com relatório por ILPI, transição de 30 dias e bloqueio só da escrita clínica de quem não tem perfil clínico (#15, PR #228, migration 034).
- **D5 (ordem dos complementares):** Configurações, Auditoria, Relatórios, Agenda, Multidisciplinar, PIA, Farmácia e estoque, Portal da família e Financeiro.
- **Homologação:** migrations 029 a 034 aplicadas em ordem no Neon só por decisão humana; no Render, rewrite de `/api/*` e `VITE_API_BASE_URL`.
- **Follow-ups abertos:** #163, #164, #165, #166, #173, tela de estorno da saída, fuso horário da grade de doses (M9), UUID em `Documentos.tsx`, validação visual do M1 e do M5.

## 21. Complementares D5 integrados (06/11/2026)

Autorização escrita do responsável, com exceção ao FEATURE_FREEZE e, para o lote final, PR único.

- **Integrados:** Configurações (PR #260), Auditoria (PR #263), Relatórios (PR #265), Agenda, Multidisciplinar, PIA, Farmácia e estoque e Financeiro básico (PR #272, migration 035).
- **Definições:** PIA é o plano global da vida do residente, separado do PAIS, que concentra a atenção à saúde. Financeiro é controle manual de mensalidades, sem gateway, dados fiscais ou envio de cobrança. Estoque não baixa com a dose.
- **Adiado:** Portal da família, para a próxima versão; falta definir quem acessa e como autentica.

## 22. UX-NAV-4 — aba Monitoramento da ficha (em revisão)

Exceção ao FEATURE_FREEZE dada pelo responsável em 09/11/2026, só para a Issue #298 (PR #299).

- **Escopo:** aba Monitoramento na ficha do residente, com um cartão por medida que já existe em `sinais_vitais` e a evolução da medida escolhida, período de 7 a 90 dias. Só frontend: nenhuma rota, migration ou permissão nova; a aba exige `sinais_vitais:ler`.
- **Mantido do #286:** sem faixa normal, meta ou julgamento de valor; isso depende de decisão clínica registrada.
- **Fora:** ingestão hídrica e adesão à medicação (não são campos de `sinais_vitais`) e filtro de data no servidor.

## 23. UX-NAV-5 — Rotina da ILPI (integrado, PR #304)

Exceção ao FEATURE_FREEZE pedida pelo responsável em 22/11/2026, só para as Issues #302 e #303.

- **Escopo (#302):** tela `/rotina` com o mapa da rotina do turno de todos os residentes. `GET /api/plantao/mapa` é projeção só de leitura sobre ocorrências/execuções de cuidado e doses/administrações; nenhuma tabela, migration ou permissão nova. Exige `plantao:ler` e `residentes:ler`; doses só com `administracoes:ler` (#131).
- **Turnos:** manhã 7h–13h, tarde 13h–19h, noite 19h–7h, no fuso da ILPI. Faixas fixas até existir definição de turno no produto.
- **Situação da célula:** execução vigente executada/administrada = concluído; recusada/omitida = com ressalva; sem registro e já passou = atrasado; sem registro = pendente; ocorrência/dose cancelada = não se aplica.
## 24. Portal Família configurável por ILPI (integrado, PR #305)

Exceção ao FEATURE_FREEZE pedida pelo responsável em 22/11/2026, só para as Issues #302 e #303. O responsável decidiu implementar e escolher depois o que liberar.

- **Escopo (#303):** migration 037 (`portal_familia_config`, uma linha por ILPI). Portal desligado e todas as categorias bloqueadas por padrão; a equipe com `portal_familia:publicar` liga e escolhe em Configurações. Categorias: remédios, alimentação, atividades, peso, recados, agenda, mensalidades. Cada acesso do familiar é auditado.
- **Mudança:** portais liberados em #271 ficam desligados após a 037 até a equipe ligar.
- **Pendente (decisão):** resumo escrito pela equipe, pressão "na meta" (exige meta clínica, ver #286), água, sono/humor/dor, agendar visita e mensagens.

## 25. Sprint 3 da auditoria — Dimensionamento RDC 502 e leitos (em andamento)

Exceção ao FEATURE_FREEZE dada pelo responsável em 09/12/2026, só para as Issues #361, #362 e #363, com as decisões D1–D10 do PLAN READ_ONLY. `PILOT_GO` e `REAL_DATA` não mudam.

- **#361:** leito em `higienizacao` (migration 045) e alerta/aviso de leitos ativos acima da capacidade licenciada. Avisa, não bloqueia.
- **#362:** regra de dimensionamento por ILPI, versionada e gravada só pelo RT, sem valores da RDC no código; categoria assistencial do funcionário; cálculo necessário × escalado por turno; alerta `escala_insuficiente`; chaves `dimensionamento:ler/gerenciar`.
- **#363:** tela do dimensionamento na Escala e categoria no cadastro do funcionário.
- **Pré-requisito da homologação com valores reais:** o RT valida proporções, categorias, unidade de contagem e arredondamento contra o texto vigente da RDC 502.
- **Fora:** `isolamento`, hierarquia unidade → ala → quarto → leito, bloqueio da escala, alerta de validade da licença.

## Backlog Técnico (Auditoria)

> Resultado da auditoria técnica de 02/12/2026 sobre `main` (`e0ae165`). Complementa as seções funcionais acima; não altera prioridades de produto. Cada item vira Issue antes de ser executado (fluxo do `AGENTS.md`).
> Legenda: **[confirmado]** = reproduzido/verificado na auditoria; **[análise]** = encontrado lendo código, ainda não reproduzido.

### Linha de base (testes executados localmente)

| Suíte | Resultado | Observação |
|---|---|---|
| Backend `pytest -rs -n auto --dist loadgroup` (SQLite, Windows) | 1079 passaram, 2 falharam, 2 pulados — 26 min | As 2 falhas são de ambiente: `WinError 1314` ao criar symlink em `tests/test_db_safety.py` (Windows sem privilégio de symlink). Os 2 pulados exigem PostgreSQL. Matriz PostgreSQL **não** rodada localmente. |
| Frontend `npm run test` (Vitest) | 742 passaram, 3 falharam | 2 eram timeout por carga (passam isolados). `UXGRAU2 › ordena por prioridade` falha de forma determinística no local e passa no CI do mesmo commit. |
| Frontend `npm run lint` | 0 erros, 41 avisos | Quase todos `no-explicit-any`. |
| CI no GitHub (`e0ae165`) | verde | — |

E2E (Playwright), TypeScript e build não foram executados nesta auditoria.

---

### Backlog — Fase 1 — Ambiente e documentação

- [x] Commitar o guia técnico do `CLAUDE.md`.
- [x] **README desatualizado** [confirmado]: indica `storage/app.db` como banco de dev, `alembic upgrade head` criando esse arquivo (hoje bloqueado por `db_guard.py`), `docker compose up` como fluxo de dev, cadastro via `POST /auth/register` (hoje responde 410), Supabase e "Node 20+". Reescrever as seções de execução ou apontar para o `CLAUDE.md`.
- [x] Marcar `Project.md`, `Prompt.txt` e `config/*.md` com um aviso de documento histórico no topo.
- [x] Criar `docker-compose.dev.yml` para desenvolvimento local (backend com `--reload` + PostgreSQL 16 descartável + Vite), sem Caddy, domínio ou ACME. O `docker-compose.yml` atual é exclusivo do piloto.
- [x] Fixar versões de runtime: `.nvmrc` com 22 e `engines` no `package.json` (o CI usa Node 22; a máquina local usa 24), e `.python-version` com 3.11.
- [x] `backend/.env.example`: sugerir um `DATABASE_URL` de dev seguro (ex.: `sqlite+aiosqlite:///./storage/dev.db`) em vez de vazio, com comentário reforçando que nunca deve ser `app.db`. *Feito como comentário: o valor continua vazio de propósito, para a ausência falhar no boot.*
- [ ] Decidir o destino de `storage/app.db` e dos 5 backups `app.db.*` que ficam na pasta do projeto (ignorados pelo git, mas dentro da working tree). **Requer decisão humana**: não mover nem apagar sem aprovação.
- [x] Unificar ou separar com clareza `ESTADO_ATUAL_PROJETO.md` (raiz) e `docs/PROJECT_STATUS.md`. *Feito por separação: `ESTADO_ATUAL_PROJETO.md` agora se declara retrato pontual de 23/11; o snapshot mantido é o `docs/PROJECT_STATUS.md`.*
- [x] Atualizar números antigos citados em comentários (o `docker-compose.yml` falava em "823 testes no SQLite"; hoje são 1083). *O comentário agora não cita contagem.*

### Backlog — Fase 2 — Correções críticas e segurança

- [x] **Senha com mais de 72 bytes gera erro 500** [confirmado o comportamento do `bcrypt==5.0.0`, que lança `ValueError`; o 500 no endpoint vem da análise]. Os schemas só têm `min_length=8` (`schemas.py:16, 202, 203, 218, 219`), e `hash_password` é chamado em `main.py:257` (troca de senha), `fase3a.py:402` (primeiro acesso) e `portal_familia.py:97`. Validar o limite em bytes no schema, com 422 e mensagem clara, e cobrir com teste. *Feito em #333. Correção: `portal_familia.py:97` grava senha provisória gerada pelo sistema e não estava exposto; as rotas afetadas eram `PUT /auth/password` e `PUT /auth/primeiro-acesso`. As mensagens de senha deixaram de chegar com o prefixo "Value error, ".*
- [x] **Enumeração de contas pelo tempo de resposta do login** [análise]: em `main.py:208`, `if not user or not verify_password(...)` só executa o bcrypt quando o e-mail existe. Comparar com um hash fictício quando o usuário não existir. *Feito em #333, inclusive para conta sem senha utilizável (`password_hash="!"`).*
- [x] **bcrypt síncrono dentro de handler async** [análise]: `hashpw`/`checkpw` (centenas de ms) bloqueiam o event loop. Como o boot exige 1 worker (#211), um login trava todas as requisições. Usar `asyncio.to_thread`/`run_in_threadpool`. *Feito em #333 em todas as rotas async (login, troca de senha, primeiro acesso, criação/reset de usuário, funcionário, primeiro gestor e portal da família); só o script de bootstrap mantém a versão síncrona.*
- [x] **Paginação sem limite superior** [análise]: `limit: int = 100` sem `ge`/`le` em `main.py:417, 421, 976, 1123, 1312, 1401` e `fase3a.py:645, 1377, 1526, 1671`. Outros módulos já usam `Query(100, ge=1, le=500)`. Padronizar e testar `limit` negativo ou gigante. *Feito em #335, em 15 rotas: as 11 de `main.py`/`fase3a.py` (a fábrica de CRUD atende residentes, familiares e documentos) e mais 4 que a auditoria não listou, em `fase5a2d.py` (quartos/leitos, ausências, histórico de ocupação) e `platform.py` (instituições da plataforma). Intercorrências mantém o corte em 100. Um teste estrutural pelo OpenAPI exige faixa em toda rota com `skip`/`limit`.*
- [x] **`JWT_ALGORITHM` livre por variável de ambiente** [análise]: `auth.py:79`. Restringir a uma lista permitida (`HS256`) e falhar no boot fora dela, como já é feito com `JWT_SECRET`. *Feito em #333.*
- [ ] Rate limit em memória obriga 1 worker (#211, conhecido): planejar armazenamento compartilhado antes de escalar o piloto.

> Pontos verificados **sem** problema encontrado: das 229 rotas, só 5 são públicas (`/`, `/api/health`, `/api/auth/token`, `/api/bootstrap/status` e `/api/auth/register`, que responde 410). Tenant e autoria vêm da sessão; buscas por id usam `context.ilpi_id`; a vinculação de usuário a funcionário confere o tenant e responde 404. Cookies são `HttpOnly`/`Secure`/`SameSite=Strict`, com CSRF double-submit. O Caddy define HSTS, CSP, `X-Frame-Options` e `nosniff`. Upload valida o arquivo pela assinatura do conteúdo.

### Backlog — Fase 3 — Refatoração e qualidade

Backend:
- [ ] Remover código morto [confirmado por referência cruzada em `src/` e `tests/`]: `auth.check_login_failure_limit`, `schemas.UserRegister`, `MedicamentoResponse`, `MedicamentoUpdate`, `PrescricaoResponse`, `QuartoLeitoLiberar`, `AusenciaUpdate`, `AusenciaEncerrar`, `domain/validators.validate_email`, e o bloco `connect_args` sem efeito em `database.py:78-85`.
- [ ] Avaliar o modelo `PasswordResetToken` (`models.py:1175`), que não é usado: remover exige migration incremental, então decidir antes se a tabela tem futuro.
- [ ] Centralizar helpers duplicados: hora atual (`_utc` ×5, `_now` ×5, `_now_utc` ×2, `_agora` ×2) e erros HTTP (`_409`, `_conflito`, `_nao_encontrado`, `_fail`, `_deny`) num módulo comum.
- [ ] Desfazer o acoplamento por funções privadas: `platform.py`, `portal_familia.py` e `transicao_clinica.py` importam `_funções` de `fase3a.py`, e `saida_residente.py` importa de `fase5a2d.py`. Extrair essas funções para módulos públicos.
- [ ] Renomear os módulos por domínio em vez de fase (`fase3a.py`, com 1779 linhas, e `fase5a2d.py`), um módulo por PR.
- [ ] Tirar os routers de `main.py` (1597 linhas: avaliações, graus, sinais vitais, intercorrências, documentos, CRUD genérico) e levá-los para `application/`.
- [ ] Trocar `HTTP_422_UNPROCESSABLE_ENTITY` (obsoleto no Starlette 1.x) por `HTTP_422_UNPROCESSABLE_CONTENT`. Ele gera avisos de depreciação na suíte.

Frontend:
- [ ] Remover `components/ui/card.tsx` [confirmado: não é importado em lugar nenhum], ou passar a usá-lo onde há cards montados à mão.
- [ ] Tipar os erros: 31 ocorrências de `catch (e: any)` e 41 avisos de lint. Usar a função `mensagemErro` que já existe, em vez das 11 leituras diretas de `response?.data?.detail`.
- [ ] Unificar os formatadores de data (`formatDate`, `formatDateTime`, `fmtData`, `fmtDataHora`, `fmt`) em `src/lib`.
- [ ] Quebrar `pages/Dashboard.tsx` (1129 linhas) em componentes de `components/`, e depois `MeuPlantao.tsx` (682) e `Escala.tsx` (612).

### Backlog — Fase 4 — Testes e CI

- [ ] `UXGRAU2 › ordena por prioridade`: falha sempre no local (o primeiro teste do arquivo passa de 1 s no `waitFor`) e passa no CI. Investigar a relação com Node 24 ou com a lentidão da máquina e tornar o teste robusto, **sem** afrouxar a asserção.
- [ ] `test_db_safety.py`: os 2 testes de symlink falham no Windows sem privilégio (`WinError 1314`). Pular de forma explícita e justificada quando a plataforma não permitir symlink, mantendo a cobertura no CI Linux.
- [ ] Validar `docker compose config` no CI com um `.env` fictício (o próprio compose registra que um defeito de YAML só aparecia ao executar).
- [ ] Criar um script ou documentar como subir localmente a matriz PostgreSQL (3 portas, 8 databases, 11 variáveis), hoje reproduzível só pelo `ci.yml`.
- [ ] Medir cobertura (pytest-cov / vitest coverage) só para informar, sem gate no início.
- [ ] Testes de regressão para cada item da Fase 2.

### Backlog — Fase 5 — Performance (sob medição)

- [ ] Medir o custo das projeções calculadas na leitura (alertas, dashboard, Meu Plantão, passagem) com volume realista de residentes antes de otimizar. A auditoria não encontrou N+1 claro: os laços com consulta iteram sobre conjuntos fixos e pequenos.
- [ ] Revisar `pool_size=5`/`max_overflow=10` diante do limite de conexões do provedor (Neon) quando houver carga real.
