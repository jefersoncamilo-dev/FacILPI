# Decisões de Produto/PO

Registro das decisões de Produto tomadas pelo PO, com a classificação de impacto nas fases futuras. Vale junto com `docs/DOMAIN_RULES.md`. Se uma decisão daqui conflitar com o código integrado, o código vence até uma Issue alinhar os dois. Abra a Issue em vez de seguir só um dos lados.

Etiquetas:

- **[PERMANENTE]**: regra de produto estável. Mudar exige nova decisão do PO.
- **[PILOTO -> ESTRUTURAR DADOS]**: comportamento simples no piloto, com o dado salvo de forma estruturada para uso futuro.
- **[PILOTO -> REVISAR PÓS-PILOTO]**: atende ao piloto, mas volta para revisão depois.
- **[PADRÃO GLOBAL UI]**: padrão que toda tela nova ou alterada segue.
- **[GOVERNANÇA]**: regra do fluxo de engenharia.
- **[ASSUMIDO - VALIDAR NO PILOTO]**: escolha feita por um agente numa dúvida operacional menor, pela regra de autonomia abaixo. O PO valida no piloto.

## Decisões de 18/12 (piloto, janela 30/12 a 08/01)

### 1. Curatela: quem registra [PERMANENTE]

- Criam e alteram a representação legal e a curatela: **Gestor da ILPI (Admin), RT e Serviço Social (Assistente Social)**.
- Os perfis assistenciais (Enfermagem, Técnico de Enfermagem, Cuidador) **só visualizam**, pelo selo ou alerta na ficha do residente.
- O código integrado já segue isso: na migration 056, `representacao_legal:registrar` vai para Serviço Social, RT e Gestor; o Administrativo só lê; e `representacao_legal:ler` vai para a equipe que abre a ficha.
- *Nota arquitetural:* manter a estrutura pronta para anexos documentais e prazos de curatela provisória. A 056 já tem documento anexo e versões com `substitui_id`. O prazo da curatela provisória fica para uma fase futura.
- *Rótulo:* na mensagem do PO esta decisão veio como "P27". No documento pós-QA (`prompt-desenvolvedor-v1.md`, seção 5), porém, P27 são os itens e pontos de corte de TUG, Berg, MAN e GDS-15, e P20 é o texto jurídico da curatela (LBI art. 85). **P20 e P27 continuam abertas**: os rótulos neutros seguem sem texto jurídico, e os instrumentos seguem sem classificação.

### 2. Cobertura médica à noite e nos fins de semana [PILOTO -> ESTRUTURAR DADOS]

- Não é obrigatório ter médico escalado no plantão. O sistema **não bloqueia** registro clínico (intercorrência, evolução, transferência) por falta de médico no turno.
- O acionamento externo é registrado de forma estruturada: tipo (sobreaviso médico, telemedicina, SAMU, UPA/pronto atendimento, médico externo, outro), mais nome e registro profissional do externo, opcionais. Não precisa de vínculo com um usuário médico ativo na escala. O objetivo é permitir relatórios sanitários no futuro. Issue #472.
- *Rótulo:* na mensagem do PO esta decisão veio como "P20 e P30". No documento pós-QA, P30 são as consultas rápidas de status, hospitalizações e visitas (o que mostrar e para quem). **P30 continua aberta**: não se constrói nada.

### 3. Vigência da RT no PAIS (E5.2) [PERMANENTE - AUDITORIA]

- A troca de RT nunca altera PAIS passados.
- Além da chave `aprovador_funcionario_id`, o servidor grava um snapshot do aprovador no momento da aprovação: nome e registro profissional (conselho, número e UF). O dado vem da identidade autenticada, nunca do cliente. Issue #473.
- Teste em homologação: o PO aprovou criar uma **segunda RT sintética**, para validar que a troca preserva o histórico, a autoria e a responsabilidade técnica dos planos anteriores.

### 4. Feedback visual em salvamento, edição e cancelamento [PADRÃO GLOBAL UI]

- A falta de mensagem de sucesso na Agenda **conta como falha** de usabilidade (E3.1).
- Todo salvamento, edição ou cancelamento mostra um feedback visual padronizado: um toast no padrão Radix/shadcn, com o botão desabilitado durante o envio. Isso evita clique duplo e agendamento duplicado.
- O piloto começa pela Agenda (Issue #471). As outras telas adotam o padrão quando forem alteradas.

### 5. Metas do PAIS: vínculo opcional [PILOTO -> REVISAR PÓS-PILOTO]

- O vínculo do registro diário de cuidado com a meta continua opcional, para não travar a rotina rápida do plantão. Quando existe, aparece no histórico da meta.
- Atende ao critério do E3.6 no piloto.
- Backlog pós-piloto: indicadores e filtros de cuidados sem vínculo, para revisão do RT.

### 6. Merge e migrations [GOVERNANÇA]

- PRs com migration são agrupados em lotes lógicos, por exemplo o lote da Sprint 6 e o lote da Fase B.
- Cada lote espera autorização explícita do PO antes do merge, porque exige backup e migrate no Neon.
- Continua valendo o `AGENTS.md`: merge, fechar Issue, migrate em banco persistente e deploy exigem aprovação humana explícita.

## Regra de autonomia para dúvidas menores

- Os agentes não param o desenvolvimento por dúvida operacional que não esteja mapeada.
- Nesse caso, escolhem o fluxo mais seguro e menos burocrático para o plantão, registram a escolha aqui com a etiqueta **[ASSUMIDO - VALIDAR NO PILOTO]** e seguem.
- Param e perguntam ao PO **só** quando houver risco de segurança ou de LGPD, quebra de auditoria clínica ou perda de dados.
- A regra não muda os limites do `AGENTS.md`. Continuam exigindo aprovação: merge, migrate no Neon, deploy e ação destrutiva.

## Diretrizes dos próximos itens

- **Transferência hospitalar (#439 e #440).** Ao registrar a saída, a situação do residente passa a "Internado/Transferido", e os alertas e pendências de doses na ILPI ficam pausados até a alta ou o retorno. O prontuário nunca é apagado nem inativado. O histórico das doses já registradas continua intacto.
- **Consentimento LGPD (#441 a #443).** É possível registrar um aceite físico ou impresso, com data e responsável legal ou curador, sem travar a admissão. Enquanto o consentimento estiver pendente, aparece um alerta visual.
- **Balanço hídrico (#465 a #468).** O fechamento é consolidado em ciclo de 24 horas, a partir da hora de início configurada pela ILPI. Aceita medidas rápidas pré-definidas (por exemplo, copo ou xícara, com volume em mL configurado) ou entrada manual em mL. O sistema não estima o volume de saída sem medida (D9 do PLAN da Sprint 6).

## Decisões assumidas pelos agentes

Use o formato: data, Issue ou PR, dúvida, escolha feita e por quê. Etiqueta **[ASSUMIDO - VALIDAR NO PILOTO]**.

_(nenhuma até agora)_
