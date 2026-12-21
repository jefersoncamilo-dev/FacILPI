# Auditoria técnica e gap analysis — FacILPI

Comparação do FacILPI com um benchmark de ILPI de grande porte (RDC 502/2021 e LGPD), em 6 domínios e 38 funcionalidades de referência. Levantamento original em 02/12/2026, por leitura do código, das migrations e da documentação.

**Como manter:** todo PR que fechar, abrir ou mudar um item deste arquivo o atualiza no mesmo PR, citando a Issue (regra em `docs/PROJECT_GOVERNANCE.md`). Só o estado integrado na `main` entra aqui.

Legenda: ✅ implementado · ⚠️ parcial · ❌ não implementado · 🔒 depende de decisão de produto (o benchmark contraria decisão registrada em `docs/DOMAIN_RULES.md`).

## Resumo

| Domínio | ✅ | ⚠️ | ❌ | 🔒 |
|---|---|---|---|---|
| 1. Institucional, hotelaria e RDC 502 | 1 | 4 | 2 | 0 |
| 2. Admissão, avaliação multidimensional e PIA | 0 | 4 | 3 | 2 |
| 3. Rotina assistencial beira-leito | 1 | 1 | 5 | 2 |
| 4. Prontuário e segurança medicamentosa | 3 | 3 | 1 | 1 |
| 5. Farmácia, estoque e faturamento | 1 | 0 | 3 | 2 |
| 6. Urgência, família e compliance | 2 | 3 | 1 | 1 |
| **Total** | **7** | **14** | **17** | **8** |

## De-para

| Termo de referência | Nome no FacILPI |
|---|---|
| Unidade → ala → quarto → leito | `instituicoes` → `areas_operacionais` + `area_leitos` → `quartos_leitos` |
| Livro de ocorrências / passagem | `passagens_plantao` + `passagem_itens` (+ `intercorrencias`) |
| Registro de classe | `funcionarios.conselho_profissional` / `numero_conselho` / `uf_conselho` |
| Escala de cuidadores | `escalas`, `turnos`, `plantoes`, `responsabilidades` |
| Avaliação multidimensional / escalas | `avaliacoes` (instrumento em texto livre) |
| Grau de dependência | `graus_dependencia` (append-only, confirmação humana) |
| PIA multidisciplinar | PAIS (`planos_cuidados`) + `pia_versoes` + `atendimentos_multidisciplinares` |
| App beira-leito | Meu Plantão (`/plantao`) + `execucoes_cuidado` |
| Aceitação alimentar | `execucoes_cuidado.percentual_consumido` |
| Prescrição / aprazamento / checagem | `prescricoes` → `programacoes_medicacao` → `doses_previstas` → `administracoes` |
| Errata / adendo | Estorno + `substitui_id` / nova versão |
| Evento adverso / queda | `intercorrencias` (SBAR, `categoria` enumerada desde a 067, descrição curta em texto) |
| Farmácia / estoque | `estoque_itens`, `estoque_movimentos` |
| Pré-fatura | `mensalidades` |
| Boletim da família | `GET /portal/resumo` |
| Log LGPD | `auditoria` (`valores_anteriores` / `valores_posteriores`) |

## Matriz por domínio

### 1. Institucional, hotelaria e RDC 502

| Referência | No FacILPI | Status | O que falta |
|---|---|---|---|
| Hierarquia unidade → ala → quarto → leito | `areas_operacionais`, `area_leitos`, `quartos_leitos` | ⚠️ | Unidade e quarto são texto em `quartos_leitos`. |
| Status do leito | CHECK `livre/reservado/bloqueado/manutencao/higienizacao/inativo` (045, #361); ocupado = `residente_atual_id` | ⚠️ | `higienizacao` entrou na #361. Falta `isolamento`, que exige modelo próprio (D9 da Sprint 3). |
| Capacidade licenciada | `instituicoes.capacidade`, `licenca_sanitaria`, `validade_licenca` | ✅ | Alerta `leitos_acima_capacidade` e aviso na tela quando os leitos ativos passam do licenciado (#361). |
| Dimensionamento parametrizável | `regras_dimensionamento` (046), `GET /escala/dimensionamento`, alerta `escala_insuficiente`, aba Escala → Dimensionamento | ⚠️ | Backend (#362) e tela (#363): regra por ILPI versionada, sem valores da RDC no código, categoria da equipe, parcial visível. Falta só a validação dos valores pelo RT contra a RDC 502 vigente. |
| Alerta ou bloqueio de escala insuficiente | — | ❌ | Recomendado alertar; bloquear é decisão de produto. |
| Registro de classe | Campos em `funcionarios`, texto livre | ⚠️ | Sem validação de formato nem exigência por profissão. |
| Check-in "li e estou ciente" | `POST /passagens/{id}/receber` | ⚠️ | `plantoes/iniciar` não exige passagem recebida. |

### 2. Admissão, avaliação multidimensional e PIA

| Referência | No FacILPI | Status | O que falta |
|---|---|---|---|
| Escalas com escore automático | Catálogo versionado (Katz, Lawton, Braden, Morse) com pontuação e classificação calculadas no servidor (#354, 044); avaliação fora do catálogo segue como "informada" | ✅ | Tela por escala com prévia e origem do valor (#355). Tabelas marcadas como aprovadas na folha do RT. MEEM e MNA dependem de licença; GDS e Tinetti, de segunda leva. |
| Grau automático | `graus_dependencia.sugestao_classificacao` + confirmação humana | ⚠️ 🔒 | Sugestão pode vir do Katz; confirmação humana permanece. |
| PIA multidisciplinar | PAIS + `pia_versoes` | ⚠️ | Responsável por área nas metas; área fonoaudiologia. |
| Contrato digital | `admissoes.contrato_documento_id` → `documentos` | ⚠️ | Sem assinatura eletrônica. |
| Termo de consentimento LGPD | — | ❌ | Tabela de consentimento. |
| Inventário de pertences | — | ❌ | Inexistente. |
| Liberação do portal da família | `familiares.portal_ativo` + `portal_familia_config` | ⚠️ 🔒 | Manual por decisão. |

### 3. Rotina assistencial beira-leito

| Referência | No FacILPI | Status | O que falta |
|---|---|---|---|
| Interface de toque rápido | Meu Plantão | ✅ | — |
| Banho, fralda, decúbito, alimentação | Intervenções PAIS → `execucoes_cuidado`, com `tipo_cuidado` na intervenção e `detalhes` validados por tipo (#464, 066) | ⚠️ | Campos rápidos na tela (#466): tipo no PAIS e botões no registro e na correção. Falta a validação da lista pelo RT. |
| Relógio postural | Posição do decúbito nos detalhes da execução (#464) | ⚠️ | Lembrete automático fora do escopo; o intervalo vem da programação do PAIS. |
| Offline-first | — | ❌ | Sem service worker, IndexedDB ou fila. |
| Alerta nutricional | `percentual_consumido` só no portal | ❌ 🔒 | Regra configurável por ILPI. |
| Alerta de sinais vitais fora da faixa | `sinais_vitais` sem faixa | ❌ 🔒 | Faixa basal por residente definida pelo profissional. |
| Balanço hídrico 24 h | `balanco_hidrico_registros` e `balanco_hidrico_fechamentos` (#465, 065): entrada/saída em mL, período de 24 h pela hora da ILPI, fechamento pela Enfermagem/RT com foto dos totais ; tela na aba Hoje e em Configurações (#467); atalho "Registrar líquidos" no cuidado de controle hídrico (#468) | ✅ | Sem alerta nem faixa (D12). |

### 4. Prontuário e segurança medicamentosa

| Referência | No FacILPI | Status | O que falta |
|---|---|---|---|
| Alerta de alergia na prescrição | Alergias estruturadas (#344, 042) conferidas na ativação/substituição, com confirmação justificada e registrada (#345, 043) | ✅ | Só por nome/princípio ativo; sem classe nem reatividade cruzada. |
| Interações graves | Duplicidade terapêutica (mesmo medicamento, princípio ativo ou nome) na ativação (#345) | ⚠️ | Interações entre fármacos diferentes seguem abertas. |
| Aprazamento | Horários fixos → `doses_previstas`; "a cada X h" (divisores de 24) vira horário fixo e "se necessário" tem indicação, intervalo mínimo e máximo em 24 h na prescrição (#434, 062); administração sob demanda do SOS com intervalo mínimo e máximo em 24 h pedindo justificativa (#435, 063); tela de prescrição (#436) e seção "Se necessário" no cartão de doses e no Meu Plantão (#437) | ✅ | — |
| Checagem por QR | — | ❌ | Depende do offline. |
| Justificativa de recusa/omissão | Obrigatória | ✅ | — |
| Justificativa de atraso | Atraso não persistido | ⚠️ 🔒 | Janela configurável e visível. |
| Imutabilidade e errata | Estorno + substituto em doses, avaliações, sinais vitais (#339, 040) e intercorrências (#339, 041); `PUT`/`PATCH` respondem 410; versionamento | ✅ | — |

### 5. Farmácia, estoque e faturamento

| Referência | No FacILPI | Status | O que falta |
|---|---|---|---|
| Lote e validade | `estoque_movimentos.lote/validade` | ✅ | Alerta de vencimento. |
| Dispensação por turno ou ala | — | ❌ | — |
| Baixa automática pelo uso | — | ❌ 🔒 | Contraria "Estoque não baixa com a dose". |
| Item extra na pré-fatura | `mensalidades` isolada | ❌ 🔒 | Contrato/pacote e itens de fatura. |

### 6. Urgência, família e compliance

| Referência | No FacILPI | Status | O que falta |
|---|---|---|---|
| Botão de emergência | `components/shell/Emergencia` | ⚠️ | Não gera evento estruturado. |
| Ficha de transferência (SAMU) | `GET /residentes/{id}/ficha-transferencia` (#439): agregado com chave própria `ficha_transferencia:emitir` (inclui o cuidador), emissão auditada sem valor clínico; internação (ausência `hospitalizacao`) pausa alertas e pendências de doses e cuidados | ⚠️ | Tela imprimível na Emergência e no prontuário (#440). |
| Evento adverso estruturado | `intercorrencias.categoria` (067): queda, lesão por pressão, infecção, broncoaspiração, evasão ou outra; obrigatória na criação e no substituto, filtro na tela, rótulo nas listas e quedas da anamnese pela categoria, mais as antigas pelo texto (#438) | ✅ | — |
| Boletim diário | `GET /portal/resumo` | ⚠️ 🔒 | Humor e fotos (#303). |
| Auditoria LGPD append-only | `auditoria` + `add_audit()`; gatilho no banco (039), trilha no cadastro (#337) e `prontuario.acesso` em cada consulta à primeira página do prontuário (#339) | ✅ | — |
| Indicadores ANVISA | Dashboard por contagem | ❌ | Taxas de queda, LPP, infecção e mortalidade. |

## Riscos críticos

| # | Risco | Gravidade | Situação |
|---|---|---|---|
| 1 | Cadastros sem auditoria: POST/PUT de residentes, familiares e documentos sem trilha | Alto | ✅ Resolvido (#337): `make_crud_router` grava antes/depois, autor e tenant da sessão. |
| 2 | Registro clínico sobrescrito: `PUT /avaliacoes/{id}` e `PATCH /intercorrencias/{id}` | Alto | Resolvido (#339): avaliação, sinal vital e intercorrência corrigem por estorno + substituto; `PUT /avaliacoes` e `PATCH /intercorrencias` respondem 410. |
| 3 | `auditoria` sem proteção no banco | Alto | ✅ Resolvido (#337): migration 039 bloqueia UPDATE, DELETE, TRUNCATE e substituição. |
| 4 | Alergia nunca confrontada com a prescrição; sem SOS | Médio | Alergia e duplicidade resolvidas na Sprint 1 (#344, 042; #345, 043). SOS resolvido na Fase B: prescrição "a cada X h" e "se necessário" (#434, 062) e administração sob demanda (#435, 063), com as telas de prescrição (#436) e de administração (#437). |
| 5 | Escore das escalas digitado pelo cliente | Médio | Sprint 2: escala do catálogo tem escore calculado no servidor, e escore enviado junto é recusado (#354, 044). A tela por escala chegou na #355. A avaliação livre segue aceita e marcada como "informada". |
| 6 | Sem operação offline | Médio | Aberto: Sprint 7. |
| 7 | Performance: projeção de alertas, escrita em GET (`garantir_horizonte`), rate limit em memória | Médio | Aberto; rate limit em #313. |
| 8 | Leitura do prontuário não auditada | Médio | Resolvido (#339): uma linha `prontuario.acesso` por consulta à primeira página (a tela, com abas e filtros, pode gerar mais de uma), sem valores clínicos; 403/404 não geram linha. |

## Roteiro

| Sprint | Objetivo | Situação |
|---|---|---|
| 0 | Integridade e trilha LGPD | Concluída e homologada (039–041 no Neon em 04/12/2026): #337 (cadastro + 039); #339 PR A (estorno de avaliação e sinal vital, 040) e PR B (estorno de intercorrência, 041, e auditoria de leitura do prontuário); #342 (versão correta registrada pela tela no próprio estorno, testes dos leitores e health que acusa schema atrasado). |
| 1 | Segurança medicamentosa | Concluída e homologada (042 e 043 no Neon em 05/12/2026): #344 (alergias estruturadas, 042); #345 (alerta de alergia e duplicidade na prescrição, 043); #349 e #351 (ajustes). |
| 2 | Escalas com escore automático | Concluída: #354 (backend: catálogo, cálculo e 044) e #355 (tela por escala). Pendente: #356 ([PLAN] Katz → grau, depende do RT). |
| 3 | Dimensionamento RDC 502 e leitos | Em andamento: #361 (higienização e alerta de capacidade, 045); #362 (backend do dimensionamento, 046); #363 (tela do dimensionamento). Exceção ao FEATURE_FREEZE dada pelo responsável em 09/12/2026, só para essas três Issues. |
| 4 | Urgência, eventos adversos e indicadores | Não iniciada |
| 5 🔒 | Alertas clínicos configuráveis | Depende de decisão |
| 6 | Rotina estruturada e balanço hídrico | Em andamento: #464 (tipo de cuidado e detalhes, 066), #465 (balanço hídrico, backend), #466 (campos rápidos na tela), #467 (cartão do balanço), #468 (atalho "Registrar líquidos"). |
| 7 | Offline-first | Não iniciada |
| 8+ 🔒 | QR, consentimento, estoque→fatura, interações | Depende de decisão |

Os valores de proporção da RDC 502 devem ser validados pelo responsável técnico contra o texto vigente antes da Sprint 3.
