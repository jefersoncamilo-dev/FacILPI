# Domain Rules — FacILPI

## Princípio do produto

FacILPI é um sistema para ILPIs, não um sistema hospitalar por padrão. Separe gestão institucional, cuidados cotidianos e atos/informações relacionados à saúde.

## Regra de repercussão

Sempre pergunte: "Se este dado for criado ou alterado aqui, onde ele deve repercutir no restante do sistema?"

Avalie residente, familiares, prontuário, PAIS, tarefas/rotina, agenda, medicamentos, alertas, dashboard, Meu Plantão, passagem de plantão, quarto/leito, estoque, financeiro, equipe e auditoria.

Mapear repercussão não significa implementar automação. Automatize somente quando houver justificativa operacional e escopo aprovado.

## Estados críticos

Procure uma única fonte de verdade para estados críticos, especialmente:
- residente ativo/inativo;
- presença/ausência/hospitalização/saída;
- medicação prevista/administrada/recusada/omitida;
- PAIS e sua versão vigente;
- programação/ocorrência/execução assistencial;
- autoria/executor;
- tenant;
- perfil/permissão.

## Residente

O Residente é o centro da arquitetura funcional. Processos como Admissão não substituem a entidade Residente nem devem criar uma segunda pessoa para representar o mesmo indivíduo.

### Alergias (#344, migration 042)

A fonte oficial da alergia é `alergias_residente` (`/api/alergias`): substância, tipo (medicamento, alimento, outro), gravidade (leve, moderada, grave, não se sabe) e reação opcional, com ILPI e autor da sessão. "Nega alergias conhecidas" é um registro explícito (`nenhuma_conhecida`), diferente de "não informado" (nenhum registro ativo); os dois não convivem: para mudar de um para o outro, inativa-se o atual. Nada é editado nem apagado: corrigir = inativar com motivo e registrar de novo; o histórico fica. A mesma substância (sem acento, maiúsculas ou espaços extras) não pode estar ativa duas vezes.

O texto antigo `residentes.alergias` saiu do contrato de escrita (D6): continua na leitura e aparece na tela rotulado como "anotação anterior, não estruturada". Não há migração automática do texto (seria inferência clínica).

Permissões (D7): `alergias:ler` para Cuidador, Enfermagem, Médico, Responsável Técnico e `ilpi_admin`; `alergias:registrar` e `alergias:inativar` só para Enfermagem, Médico e RT. Administrativo e Platform Superuser não recebem. A conferência da alergia contra a prescrição está em Medicação (#345).

## Avaliações e grau de dependência

Avaliação é um fato/instrumento registrado. Grau de dependência oficial exige confirmação humana e histórico próprio. Não automatize decisão clínica nem use o campo legado de Residente como nova fonte oficial.

- **Correção de avaliação e sinal vital (#339, decisão D2, migration 040):** nenhum dos dois é editado. `PUT /avaliacoes/{id}` responde 410. A correção é o estorno, no modelo do estorno de dose: motivo obrigatório, substituto opcional (registro novo, do mesmo residente, que aponta para o original e herda a data do fato se outra não for informada), nada apagado, original visível como estornado. Permissões próprias `avaliacoes:corrigir` e `sinais_vitais:corrigir`, só para Enfermagem e Responsável Técnico (templates e clones por chave); Cuidador, Médico, `ilpi_admin` e Platform Superuser não estornam. Quem estorna e o autor do substituto vêm da sessão.
- Registro estornado não vale como atual: avaliação estornada não cumpre validade (alerta de avaliação vencida) nem requisito de admissão, e não serve de origem nova para grau de dependência ou PAIS (D5; vínculos já existentes ficam). Sinal vital estornado sai da última aferição, dos gráficos, do painel e do portal da família. O Prontuário mostra os dois com o motivo e o vínculo com o substituto.
- **Escalas com escore calculado (#354, Sprint 2, migration 044):** o catálogo de escalas fica no código (`backend/src/application/escalas.py`). Cada escala tem `codigo` e `versao`; a primeira leva traz Katz, Lawton, Braden e Morse. MEEM e MNA dependem de licença; GDS e Tinetti ficam para depois. Para uma escala do catálogo (`instrumento_codigo` no payload), o cliente envia só `respostas` (item → opção). O servidor exige todos os itens, recusa item ou opção inválidos (422 `AVALIACAO_RESPOSTAS_INVALIDAS`) e calcula `pontuacao` e `classificacao`. Se `pontuacao` ou `classificacao` vierem junto, a resposta é 422 `AVALIACAO_ESCORE_CALCULADO`. O tipo e o instrumento gravados são os canônicos do catálogo, no padrão que já existia na homologação: `tipo` é a categoria e `instrumento` é a escala. Katz e Lawton ficam como "Funcional", Morse como "Risco de queda" e Braden como "Risco de lesão por pressão". Um nome enviado que não seja o canônico nem aponte a mesma escala dá 422 `AVALIACAO_INSTRUMENTO_DIVERGENTE`. A avaliação grava `instrumento_codigo`, `instrumento_versao` e `escore_origem = calculado`. Mudança de pontos ou de faixas gera uma `versao` nova, e as avaliações antigas não são recalculadas. Sem `instrumento_codigo`, a avaliação segue livre, como antes, com `escore_origem = informado`. O substituto do estorno segue a mesma regra. Todas as avaliações anteriores à 044 ficam como `informado` e nada é recalculado. `GET /avaliacoes/instrumentos` (`avaliacoes:ler`) devolve o catálogo. Na tela (#355), a escala do catálogo tem formulário próprio (um item por vez no celular) e uma prévia rotulada como prévia; o valor gravado é sempre o devolvido pelo servidor. A lista e o detalhe dizem a origem do valor: "pontuação calculada" ou "pontuação informada". O estorno de uma avaliação calculada usa o mesmo formulário, e o servidor recalcula. **Itens, pontos, faixas e categorias das quatro escalas foram marcados como aprovados na folha de conferência do Responsável Técnico (nome e data do parecer ainda pendentes). Qualquer ajuste futuro vira versão nova da escala.**
- **Nome canônico (D5):** a admissão (requisito de avaliação) e o alerta de avaliação vencida tratam como a mesma escala qualquer grafia que traga o epônimo (por exemplo "Katz", "Índice de Katz" ou "katz"), além do código gravado. Vale a escala nomeada, mesmo com a categoria trocada: as 2 avaliações "Risco de queda · Katz" da homologação contam como Katz (decisão de 08/12/2026). Um texto que cite duas escalas, ou nenhuma do catálogo, continua comparado pelo texto exato. É o caso de um requisito só com a categoria ("Funcional"), que a avaliação calculada cumpre porque grava a mesma categoria. O histórico não é reescrito. O id do alerta de vencida continua sendo o hash do tipo e do instrumento da avaliação mais antiga do grupo, que é o mesmo de antes quando o grupo tem uma grafia só.
- A classificação da escala é informativa. O grau de dependência continua sugerido a partir da `classificacao` e confirmado por uma pessoa; ligar o Katz ao Grau I/II/III é a #356 ([PLAN], depende do RT).


### Autoria de avaliações, sinais vitais e intercorrências (029)
O autor é o usuário da sessão, gravado em `autor_id` (FK para `users`). O nome em texto (`profissional` / `responsavel`) continua sendo gravado como foto do nome no momento do registro e nunca vem do payload. Registros anteriores à 029 receberam `autor_id` só a partir da auditoria de criação; o que não casou sem ambiguidade ficou sem autor, com o nome em texto preservado. Intercorrência não é editada (#339): a correção é o estorno com substituto, e o substituto é um registro novo do usuário que corrigiu; o original mantém o seu autor.
## Documentos

Obrigatoriedade documental é uma regra institucional/processual. Validade temporal não deve alterar automaticamente o status do documento sem regra explicitamente aprovada. Em Admissão, documento obrigatório só é considerado atendido conforme o contrato atual do módulo; não invente uma lista universal de documentos obrigatórios.

## Saída do residente (N2, 030)

Óbito (data e hora; na ILPI ou em hospital), transferência (outra instituição ou hospital, com destino), desligamento (fim de contrato, a pedido da família, do residente ou da ILPI) e retorno à família ficam em `residente_saidas`, append-only, com o autor da sessão e auditoria própria. Só residente "Ativo" sai; a situação passa a "Falecido", "Transferido", "Desligado" ou "Retornou a familia" na mesma transação, e há no máximo uma saída vigente por residente.

- Registra: `residentes:registrar_saida` (Administrador da ILPI, RT, Enfermagem e Administrativo, templates e clones). Cuidador, Médico e Platform Superuser não registram; profissão não concede.
- Leito: liberado só se quem registra marcar a opção e tiver `quartos_leitos:atualizar`; nada é liberado sozinho.
- PAIS, prescrições e programações: não são encerrados pela saída. A tela lista as pendências (cada origem pela sua leitura) e cada uma segue a ação humana do próprio módulo.
- Estorno: `residentes:estornar_saida` (Administrador da ILPI e RT), com motivo; o registro original continua visível e o residente volta a "Ativo"; o leito não volta sozinho.
- Repercussão: residente que saiu deixa de gerar alertas em todas as regras e sai do turno (Meu Plantão, fila do plantão, passagem). A saída aparece no prontuário com `residentes:ler`. "Em admissão" segue pelas regras da Admissão.

## Quarto/leito e ausência

Leito representa ocupação estrutural. Ausência/hospitalização representa presença física temporariamente alterada. Não libere leito automaticamente apenas porque existe ausência.

Ocupação é derivada do residente atual; a edição do leito não a contorna. Leito com residente ocupante só aceita a situação `livre` na edição, e a inativação acontece somente pela ação própria de inativar, que exige a permissão dela e recusa leito ocupado.

**Higienização e capacidade (#361, migration 045).** Situações do leito: `livre | reservado | bloqueado | manutencao | higienizacao | inativo`. `higienizacao` é leito sem ocupante e indisponível: marcada e desmarcada pela edição (como as demais), recusada em leito ocupado e recusada por alocar e transferir, que exigem `livre`. Conta como indisponível no resumo da tela e no dashboard. Leitos não inativos acima de `instituicoes.capacidade` geram o alerta `leitos_acima_capacidade` e um aviso na tela de Quartos e leitos (`GET /quartos_leitos/capacidade`, com `quartos_leitos:ler`). Avisa, não bloqueia a criação nem a reativação de leito. Capacidade não informada não gera aviso. `isolamento` ficou fora (decisão D9 da Sprint 3): exige modelo próprio, porque o leito ocupado continua `livre`.

**Internação hospitalar e pausa (#439, decisão do PO de 18/12).** Residente internado é o que tem ausência `hospitalizacao` em andamento: ela começa quando a equipe registra a ida ao hospital (`POST /ausencias`, com `ausencias:criar`) e termina no retorno ou na alta (`POST /ausencias/{id}/encerrar`, com `ausencias:atualizar`), as duas auditadas. A situação cadastral continua "Ativo": "Internado" é derivado da ausência, sem segunda fonte de verdade, e a transferência definitiva continua sendo a saída (`residente_saidas`). Dose prevista e cuidado programado com horário dentro da internação ficam **pausados**: não viram alerta "sem registro", não entram no Meu Plantão (fila do plantão) nem nas pendências da passagem, e ficam fora do percentual do portal. As listas de doses e de ocorrências marcam o item com `pausada_internacao`. Nada é cancelado nem apagado: a dose segue `prevista`, o registro continua possível, o prontuário e as doses já registradas ficam intactos. Depois do retorno, o que é previsto volta a valer; o que caiu dentro da internação segue pausado. O que venceu antes da ida ao hospital continua "sem registro". Saída temporária não pausa. O leito não é liberado pela internação.

## Ficha de transferência hospitalar (#439)

`GET /residentes/{id}/ficha-transferencia`, com a chave própria `ficha_transferencia:emitir` (Enfermagem, RT, Médico, Gestor da ILPI e Cuidador, templates e clones; D5). A ficha não depende das chaves de cada seção, porque à noite às vezes só há cuidador. É um agregado só de leitura, do tenant da sessão, com:
- identificação (nome, nome social, data de nascimento, CNS e CPF; D7) e a internação em andamento;
- grau de dependência ativo;
- alergias ativas;
- prescrições ativas e vigentes no dia local da ILPI (`inicio` ≤ hoje ≤ `termino`, como na geração das doses) com a posologia (horários, "a cada X h" ou "se necessário" com indicação, intervalo mínimo e máximo em 24 h);
- os 3 últimos sinais vitais não estornados;
- contatos (familiares, curador da representação vigente e médico que acompanha, com vínculo ativo e funcionário ativo);
- nome, telefone e endereço da ILPI.

Alergia inativa, prescrição suspensa, encerrada ou fora da vigência, médico afastado ou inativo e sinal vital estornado não entram. Seção vazia volta com aviso explícito ("Sem prescrição ativa"), nunca omitida. `emitida_em` e `emitida_por` vêm da sessão. Cada emissão grava `ficha_transferencia.emitida` com as seções e as vazias, sem valor clínico. Residente de outra ILPI dá 404; o Médico sem vínculo ativo recebe 403 (052); o Platform Superuser não emite. Nada exige médico escalado no turno.

## Intercorrências

Intercorrência é evento relevante com histórico, gravidade/situação e providências/desfecho conforme contrato. Não transforme automaticamente todo cuidado, sinal vital ou ocorrência em Intercorrência e não gere tarefas/avisos fora de regra aprovada.

Correção (#339, D1/D4): `PATCH /intercorrencias/{id}` responde 410. Quem tem `intercorrencias:corrigir` (só Enfermagem e Responsável Técnico no template) estorna com motivo obrigatório (`POST /intercorrencias/{id}/estornar`), opcionalmente com um substituto: registro novo do mesmo residente — aberto, ou encerrado com o mesmo desfecho quando o original já estava encerrado (corrigir não reabre) —, com a hora do fato do original por padrão (nunca no futuro), autor e ILPI da sessão. O original fica intacto, marcado com quem estornou, quando e o motivo, e continua no prontuário. Estornada não encerra (409), não conta como aberta e sai de alertas, Dashboard, relatórios, Meu Plantão, rotina e da prévia da passagem; o PAIS não aceita vínculo novo com ela (vínculos existentes ficam).

A leitura devolve o registro como gravado, inclusive valores anteriores ao contrato atual (situação `"Aberta"`/nula, tipo vazio, gravidade ausente). Só `aberta` entra em plantão, alertas e contagem de abertas; situação fora de `aberta`/`encerrada` não é tratada como aberta nem apresentada como encerrada, e não é normalizada sem decisão registrada.

## Medicação

O sistema registra a prescrição informada; não emite decisão clínica automaticamente. Prescritor clínico e autoria técnica são conceitos distintos.

Estados e correções devem preservar histórico. Não trate Dose Prevista como Tarefa. Não introduza tolerância, classificação automática de cedo/tarde, estoque/lote ou decremento automático fora de uma Issue própria.

### Tipo de posologia: horários fixos, "a cada X horas" e "se necessário" (#434, migration 062)

- **Tipo (`prescricoes.tipo_posologia`):** `horarios_fixos` (todo o legado), `intervalo` ou `se_necessario`. Os parâmetros de cada tipo só existem nele (CHECK no banco e validação na API).
- **"A cada X horas" (D9):** `intervalo_horas` só aceita divisores de 24 (1, 2, 3, 4, 6, 8, 12, 24). Na ativação informa-se só o primeiro horário; o servidor gera os horários do dia (ex.: 06:00 a cada 8 h → 06:00, 14:00, 22:00) e grava a programação como horário fixo. Daí em diante materialização, janela de tolerância (048) e divergências são as do horário fixo. Intervalo que não divide 24 (36 h, 48 h, dias alternados) fica fora.
- **"Se necessário" (SOS, D11):** a prescrição exige a indicação (texto do prescritor; o sistema não sugere limiar clínico), o intervalo mínimo entre doses (minutos) e o máximo de doses em 24 horas. A ativação cria a programação sem horários e sem dose prevista; o horizonte do plantão e a reconciliação ignoram o SOS. A dose do SOS nasce junto da administração (`doses_previstas.origem = 'sob_demanda'`, #435).
- **Frequência:** no intervalo e no SOS é escrita pelo servidor ("a cada 8 h", "se necessário"). Em horário fixo, texto de SOS ou intervalo na frequência continua recusado, com a orientação de escolher o tipo de posologia.
- **Quem (D10):** prescreve quem tem `prescricoes:criar` (com o vínculo médico da 052); nenhuma chave nova. A checagem de alergia e duplicidade (043) vale para os três tipos, inclusive um SOS do mesmo fármaco de uma prescrição fixa.
- **Substituição:** a nova versão traz a própria posologia no payload de `substituir`, como dose e via.

### Administração "se necessário" (#435, migration 063)

- **Registro:** `POST /administracoes/sob-demanda`, com `administracoes:criar` (o cuidador não; D10). Sob a trava da prescrição, cria na mesma transação a dose (`origem = 'sob_demanda'`, horário previsto = horário do fato) e a administração. A dose guarda o motivo ("por que agora", `doses_previstas.motivo_sob_demanda`, obrigatório). Executor e ILPI vêm da sessão; prescrição de outra ILPI é 404.
- **Só no SOS ativo:** prescrição de horário fixo ou intervalo, rascunho, suspensa ou encerrada responde 409; fato no futuro, antes da ativação ou fora da vigência, 422.
- **Resultados (D13):** `administrada` ou `recusada` (com o motivo da recusa); `omitida` não se aplica.
- **Divergências (D11):** quantidade diferente da prescrita, outra dose dada a menos que o intervalo mínimo (antes ou depois do horário informado) e mais doses que o máximo nas 24 h anteriores. Elas pedem justificativa (409 `REGISTRO_DIVERGENTE`, padrão 048), não bloqueiam e ficam gravadas no registro. Conta o que foi dado na prescrição e nas versões que ela substituiu. A janela de horário não se aplica ao SOS. Recusa não tem divergência.
- **Estorno:** sem substituto, a dose sob demanda também é cancelada, com o motivo do estorno. Com substituto, a dose fica, e o substituto não recalcula divergência; `omitida` é recusada.
- **Nunca pendente:** Central de Alertas (`doses_sem_registro`), passagem, plantão (agenda e Meu Plantão) e portal da família consideram só `origem = 'programada'`. No portal, o SOS fica fora do percentual de doses dadas (D12). O mapa do turno mostra o que foi registrado, inclusive o SOS.
- **Resumo na prescrição:** `sos_resumo` (último registro e resultado, última dose dada, "pode a partir de" = última dose dada + intervalo mínimo, e doses dadas nas últimas 24 h). Informa; quem decide dar é o profissional.
- **Tela (#437):** a seção "Se necessário" fica no cartão de doses do residente (tela Medicação e abas Hoje e Medicação do prontuário) e no Meu Plantão, onde lista o SOS ativo de todos os residentes (`GET /prescricoes?situacao=ativa&tipo_posologia=se_necessario`) e segue os filtros de residente e tipo da tela. Cada prescrição mostra a indicação, o último registro (hora e quem), "pode a partir de" (só enquanto está no futuro) e "N de M nas últimas 24 h". O "Dar agora" fica sempre ativo, sem bloqueio (D11), e só aparece para quem tem `administracoes:criar`. O diálogo pede o motivo, a hora (no minuto corrente vale o instante de agora) e o resultado (dar ou recusar); a divergência devolvida pelo servidor pede justificativa. A dose SOS registrada entra na lista do dia com a etiqueta "Se necessário", nunca "Atrasada", e não se registra pela lista. Na correção não há "Não administrada", e anular avisa que a dose é cancelada.

### Alerta de alergia e duplicidade na prescrição (#345, migration 043)

O sistema avisa; a pessoa decide; a decisão fica registrada. Nada é bloqueado de forma automática.

- **Quando:** ao ativar uma prescrição e ao substituir (que ativa a nova versão). A criação do rascunho continua livre e já devolve os alertas (`alertas`), para a tela avisar cedo.
- **Alergia (D2):** cada alergia ativa de `alergias_residente` é comparada com o nome e o princípio ativo do medicamento, sem acento, maiúsculas nem pontuação, por palavra inteira (nos dois sentidos: "dipirona" casa com "Dipirona Sódica 500 mg"). Não cobre classe nem reatividade cruzada; a tela declara essa limitação. Sem princípio ativo cadastrado, só o nome conta (o cadastro rápido pede o princípio ativo e avisa se ficar vazio).
- **Texto legado (D6):** se o residente tem texto em `residentes.alergias` e nenhum registro ativo em `alergias_residente` (nem "nega alergias conhecidas"), há o alerta "alergia anotada em texto livre, não estruturada".
- **Duplicidade (D5):** outra prescrição do mesmo residente, `ativa` ou `suspensa`, com o mesmo medicamento, o mesmo princípio ativo ou o mesmo nome. A versão que está sendo substituída não conta. Rascunho aparece só como informação.
- **Confirmação (D3):** com alerta que exige confirmação, `ativar` e `substituir` respondem 409 `MEDICACAO_ALERTA_PENDENTE` com a lista, sem efeito. Para seguir, o payload traz `confirmacoes` (as chaves de **todos** os alertas atuais que exigem confirmação, nem mais nem menos) e `justificativa_alerta`. Alerta novo entre a tela e o envio volta como 409. A checagem roda dentro da transação da ativação.
- **Quem confirma (D4):** `prescricoes:confirmar_alerta`, de Enfermagem, Médico e RT (template e clones). Cuidador, Administrativo, `ilpi_admin` e Platform Superuser não confirmam; sem a chave, a pessoa vê o alerta e recebe 403 ao tentar confirmar.
- **Concorrência:** a ativação trava o residente antes de conferir; duas ativações do mesmo residente, ou uma ativação e um registro de alergia, passam uma de cada vez.
- **Quem vê o alerta:** o texto do alerta (substância e gravidade da alergia, prescrição duplicada) vai a quem cria ou ativa a prescrição, mesmo sem `alergias:ler` num perfil personalizado: o aviso é o próprio controle de segurança.
- **Registro:** cada alerta confirmado vira uma linha em `prescricao_alertas` (tipo, chave, retrato do texto, justificativa, quem e quando, da sessão), append-only no banco, com auditoria `prescricoes.confirmar_alerta`.
- **Fora:** interações medicamentosas, reatividade por classe, banco nacional de fármacos, aviso na hora da dose e confirmação por segunda pessoa.

## PAIS

O PAIS é versionado e possui responsabilidades humanas explícitas de revisão/aprovação. Avaliações, grau de dependência, sinais vitais, intercorrências e medicação podem repercutir no contexto, mas não alteram automaticamente o PAIS sem decisão humana/contrato aprovado.

Fluxo principal: necessidade → meta → intervenção. Programação e execução pertencem à rotina assistencial.

## Rotina assistencial

Programação não é execução. Ocorrência esperada não é execução. Profissional designado não é necessariamente executor. Executor deve ser derivado da sessão autenticada quando o contrato do módulo assim define.

Pendências/atrasos derivados não devem ser materializados ou classificados automaticamente sem regra aprovada. Não adicionar tolerâncias escondidas.

### Balanço hídrico de 24 h (S6.3, #465, migration 065)
- **Registro:** entrada (vias oral, enteral, parenteral, outra) ou saída (diurese, evacuação, vômito, drenagem, outra) em mL, de 1 a 5.000 por registro. O limite é trava de digitação, não faixa clínica (D8, D10). A saída que não dá para medir (fralda sem pesagem) entra como "sem medida", sem volume: o sistema não estima mL e avisa que o saldo é parcial (D9). Autor da sessão.
- **Medidas rápidas (decisão do PO de 18/12):** a ILPI configura em Configurações até 12 medidas com nome e volume em mL (ex.: copo 200 mL, xícara 150 mL). O registro informa a medida **ou** o mL. Com a medida, o servidor grava o volume configurado e o nome da medida como foto do ato: mudar a medida depois não altera o que já foi registrado. Sem medida configurada, vale só o mL.
- **Instante:** nada no futuro, e no máximo 24 h para trás (padrão G7). Residente que saiu da ILPI não recebe registro (409).
- **Correção:** estorno com motivo e substituto opcional (`balanco_hidrico:corrigir`, Enfermagem e RT). O original fica, marcado.
- **Período:** 24 h corridas a partir da hora de início da ILPI (`parametros_ilpi.balanco_hidrico_hora_inicio`, Configurações; vazio = 07:00), no fuso da ILPI (D5). Os subtotais por turno (manhã 7–13, tarde 13–19, noite 19–7) e por via são só informativos.
- **Fechamento:** só depois do fim do período, por Enfermagem ou RT (`balanco_hidrico:fechar`, D7), com a foto dos totais (entrada, saída, saldo, nº de registros, nº de saídas sem medida) e observação opcional. Há no máximo um fechamento vigente por residente e período. Período fechado não recebe nem perde registro (409). Para corrigir, estorna-se o fechamento com motivo, corrige-se e fecha-se de novo (D11).
- **Quem vê e registra:** ler: Cuidador, Enfermagem, RT, Médico, Nutrição e Gestor. Registrar: Cuidador, Enfermagem e RT. O módulo é de ato clínico, então o Gestor e o Administrativo não escrevem. A matriz veta `fechar` a todo perfil padrão fora da Enfermagem e do RT.
- **Repercussão:** o fechamento aparece na Linha do tempo (categoria clínico). Os registros um a um ficam no cartão (D15). Sem alerta, meta ou faixa por saldo, volume ou período não fechado (D12). Nada na passagem de plantão (D13) nem no portal da família (D14).

### Meu Plantão (UX-01)
- **Horizonte (G1):** a leitura do plantão (`/plantao`, `/meu-plantao`, prévia da passagem, central de alertas) renova a materialização de ocorrências e doses que tenham menos que o limiar à frente, reaproveitando a materialização idempotente e auditada. Nunca retroativa (a partir de agora), sempre no escopo da sessão; conflito concorrente não derruba a leitura.
- **Local (G3) e grau na fila:** cada item traz o local do leito atual e o grau de dependência **ativo** do residente, como atributos de um item já autorizado por `plantao:ler`. Não concede listar quartos/leitos nem ler o histórico de graus (`grau_dependencia:ler` continua exigido para isso).
- **Janela da fila:** por padrão começa 24 h atrás, para que o atrasado apareça. É recorte de apresentação, não tolerância de atraso.
- **Registro rápido:** "Realizado" salva no ato; "Recusado" e "Não realizado" exigem motivo. O horário realizado é o instante do registro; o backend recusa horário futuro.
- **Lote:** conveniência de tela. Cada cuidado marcado vira **uma** execução própria (executor da sessão, auditoria individual); falha num item não desfaz os demais. Só cuidados entram no lote — medicação e intercorrência, nunca. O atalho de grupo só marca o que já venceu ou vence em até 1 h; cuidados mais distantes só entram marcados um a um.
- **Correção (decisão A, UX-01F):** o cuidador registra, mas não corrige. Enfermagem e RT corrigem por estorno (`execucoes:corrigir`); o administrador da ILPI só durante a transição da #15, com motivo obrigatório: trocar o resultado (substituto no mesmo horário do fato) ou anular (estorno sem substituto; o cuidado volta para a fila). Nada é apagado e o registro original fica visível como corrigido. A tela lista os registros das últimas 24 h com o cuidado e quem registrou.
- **Correção de dose (#11, decisão D2 = sim, migration 033):** a regra deixa de ser só de cuidados. O estorno de administração de dose segue o mesmo modelo — motivo obrigatório, substituto opcional (mesmo horário do fato), nada apagado, original visível como corrigido, janela de 24 h na tela ("Corrigir doses" no Meu Plantão, com o medicamento e quem registrou) —, com permissão própria `administracoes:corrigir`, só para Enfermagem e Responsável Técnico (templates e clones por chave). Cuidador, Médico, `ilpi_admin` e Platform Superuser não estornam dose. "Anular" (estorno sem substituto) devolve a dose a pendente. O Prontuário mostra a administração estornada com o motivo.
- **Percentual de refeição (G4, decisão D6, migration 032):** a refeição é registrada como execução de cuidado do PAIS, sem tabela própria. Ao registrar "Realizado", a pessoa pode informar quanto foi consumido — 0, 25, 50, 75 ou 100 % (`percentual_consumido`, opcional, CHECK no banco e validação no schema; recusado com recusa/omissão). Na tela são cinco botões grandes, abertos quando a descrição do cuidado indica refeição e recolhidos nos demais. Nada é obrigatório.
- **Tipo de cuidado e detalhes da execução (Sprint 6, #464, migration 066):**
  - A intervenção do PAIS tem `tipo_cuidado` opcional, de lista fixa validada na API: `banho`, `troca_fralda`, `mudanca_decubito`, `alimentacao`, `controle_hidrico`, `outro`. A nova versão do PAIS copia o tipo. O que já existe fica sem tipo até alguém marcar; nada é inferido pelo nome (D4).
  - A execução "Realizado" aceita `detalhes` (JSON opcional), validado pelo tipo **da intervenção**, que o servidor lê pela ocorrência. O cliente nunca informa o tipo (D1, D3):
    - troca de fralda: diurese (sim/não), volume estimado (pouco/moderado/muito), aspecto da urina (clara/concentrada/avermelhada/outro), evacuação (sim/não), aspecto das fezes (formadas/pastosas/líquidas/endurecidas);
    - mudança de decúbito: posição (dorsal, lateral direito, lateral esquerdo, sentado ou semi-sentado, ventral);
    - banho: modalidade (chuveiro, leito, assistido);
    - os demais tipos não têm campos rápidos.
  - Todos os campos são opcionais e descritivos: nenhum define faixa clínica nem classifica o registro. Campo de outro tipo, valor fora da lista, incoerência (ex.: sem diurese com aspecto da urina), detalhes com recusa/omissão ou em intervenção sem tipo: 422. A mesma regra vale no substituto do estorno.
  - O JSON gravado leva o próprio tipo, para continuar legível se a intervenção mudar de tipo depois. A Linha do tempo descreve os detalhes ("com diurese, urina clara").
  - `percentual_consumido` continua coluna própria (D2). Volume hídrico nunca entra nos detalhes: mora só no balanço hídrico (D8).

## Escrita clínica do administrador da ILPI (#15, decisão D3 = opção B, migration 034)

> **Revertida pela #367 (migration 047).** Desde a 047 o Gestor/Administrador da ILPI recebe todas as permissões concedíveis, inclusive estas 17 escritas. O texto abaixo descreve o recorte que valeu da 034 à 046; o mecanismo de carência (`security._carencia_clinica`) segue no código e não tem efeito quando as escritas estão nos grants.

- O template `ilpi_admin` e seus clones (por chave) deixam de ter as 17 escritas clínicas de `security.ESCRITAS_CLINICAS_ADMIN` (lista congelada na 034): avaliações (criar/atualizar), grau de dependência, sinais vitais, intercorrências (criar/atualizar), PAIS (criar/atualizar/revisar/aprovar/encerrar), programações (criar/atualizar/inativar), cancelamento de ocorrência e execução/correção de cuidados. Leituras, Dashboard, Alertas (inclusive assumir) e a gestão institucional (usuários, perfis, equipe, residentes, documentos, quartos, escala, passagem) continuam. Nenhum histórico clínico é apagado; saem só vínculos perfil–permissão.
- **Prazo, contado por ILPI:** a 034 grava em `transicao_admin_clinico` uma linha por ILPI existente com `prazo = instante do upgrade + 30 dias`. Até o prazo, a sessão do `ilpi_admin` daquela ILPI mantém as 17 escritas por carência (contexto, `require_permission` e permissões da sessão); depois, perde só elas. ILPI criada depois da 034 não tem linha e já nasce sem as escritas no administrador. Para ajustar o prazo de uma ILPI, o responsável altera a linha dela nessa tabela, com decisão registrada.
- **Aviso:** no Início, o administrador vê o prazo e, se ninguém na ILPI tem perfil clínico atribuído (vínculo ativo e vigente a perfil ativo, que não é o `ilpi_admin`, com ao menos uma das 17 escritas), o pedido para atribuir Enfermagem, Responsável Técnico ou Cuidador, com atalho para a Equipe. `GET /api/transicao-clinica/` (ILPI da sessão).
- **Relatório por ILPI (Platform, só leitura):** `GET /api/platform/transicao-clinica` (escopo global, `ilpis:ler`) lista cada ILPI com prazo, se está em carência, se já tem perfil clínico atribuído e o que o administrador perde. Rodar no ambiente alvo com a sessão do Platform Superuser, por exemplo `curl -H "Authorization: Bearer $TOKEN" -H "X-Scope: global" https://<host>/api/platform/transicao-clinica`. Não há script contra o banco: o relatório usa a API e não escreve nada.
- Platform Superuser continua sem acesso clínico; atribuir perfil institucional segue com o `ilpi_admin` (exceção nomeada da matriz).

## Perfis padrão e permissões por função (#367, migration 047)

Decisões aprovadas em 09/12/2026 (D1, D2, D3, D5, D6 e R1–R3).

- **Perfis padrão (D1):** toda ILPI nasce com os clones dos 10 perfis padrão: `ilpi_admin` (exibido como Gestor/Administrador da ILPI), `administrativo`, `cuidador`, `enfermagem`, `medico`, `responsavel_tecnico`, `fisioterapeuta`, `nutricionista`, `psicologo` e `assistente_social` (`fase3a.provisionar_perfis_padrao`, na criação pela plataforma e no onboarding, com `perfil.clonado` na auditoria). `familiar_portal` segue clonado na primeira liberação do portal. Os templates globais (`ilpi_id` nulo) são o modelo de fábrica.
- **ILPIs existentes (D2):** a 047 cria só o clone que falta em cada ILPI, copiado do template; clone existente não é reescrito (recebe só os acréscimos abaixo). Cada clone criado pela migration fica na auditoria com `origem = 047`.
- **Gestor/Administrador = `ilpi_admin` (R1/R2):** recebe toda chave concedível em escopo ILPI. Fora dele, por definição (`security.PERMISSOES_NAO_CONCEDIVEIS_ILPI` e `MODULOS_NAO_CONCEDIVEIS_ILPI`): `ilpis:criar|ativar|suspender|inativar` (plataforma), `portal_familia:ler` (familiar) e `tarefas:*` (não implementado). **Migration que criar permissão nova deve concedê-la ao template e aos clones de `ilpi_admin`**; `test_367_perfis_padrao` falha se faltar. O perfil é do sistema: não se edita pela tela (`PUT` responde 403 `PERFIL_SISTEMA`). Onde este documento diz que o `ilpi_admin` não recebe uma chave (confirmação de alerta, estornos, escritas clínicas), vale esta regra a partir da 047. Autoria continua da sessão. Atos privativos (prescrever, administrar) ficam tecnicamente possíveis ao administrador; a responsabilidade profissional é da ILPI.
- **Demais perfis (R3):** só o que a função exerce na rotina da ILPI; a 047 só acrescentou (templates e clones), nada foi retirado. Destaques: Enfermagem e RT veem doses previstas; RT administra dose, gerencia a escala e conclui admissão; Administrativo cuida de admissões (sem concluir), quartos e leitos, agenda, mensalidades e cadastro funcional; Cuidador registra sinais vitais e vê o grau de dependência; profissionais multidisciplinares veem PAIS, Central de Alertas e aplicam suas escalas. Cuidador **não** vê Medicação nem Estoque por padrão (administração é da enfermagem); a ILPI pode liberar no próprio perfil.
- **Edição (D3):** a tela de perfis edita qualquer módulo concedível. Anti-escalada em `PUT /perfis/{id}/permissoes`, `POST /usuarios/{id}/perfis`, `POST /usuarios/` com perfil e na matriz: quem edita/atribui só concede o que possui; exceção nomeada do `ilpi_admin` da própria ILPI. A matriz lista e compara pelo clone da ILPI quando ele existe. Profissão continua sem conceder permissão; Platform Superuser continua sem módulo clínico.

## Admissão

Admissão é processo próprio e acompanha etapas sem duplicar as fontes oficiais de documentos, avaliações, quarto/leito ou PAIS. Avanços são explícitos/humanos. Cancelamento/desistência preservam histórico. Conclusão não deve disparar automaticamente medicação, tarefas, alertas, financeiro ou comunicações familiares sem regra própria.

## Prontuário longitudinal

Prontuário deve consultar/agregar fatos oficiais já persistidos. Não criar uma tabela genérica duplicando eventos apenas para montar timeline. Eventos devem manter origem e timestamps honestos. Estornos/correções devem permanecer visíveis conforme contrato.

Leitura auditada (#339, D3): cada consulta à primeira página do prontuário (sem cursor) grava uma linha `prontuario.acesso` na auditoria com quem leu, a ILPI e as origens lidas, sem valores clínicos. Abrir a tela pode gravar mais de uma linha (linha do tempo e cada aba de categoria), e trocar o filtro grava outra; a trilha registra a mais, nunca a menos. As páginas seguintes (com cursor) são a mesma leitura e não gravam; 403 e 404 também não.

## Passagem de Plantão

Deve sintetizar informações relevantes do turno sem virar nova fonte de fatos clínicos. Deve apontar para origens oficiais e permitir complemento humano quando necessário.

**Passagem persistida (#125, migration 027).** A passagem é o *registro do que foi comunicado* na troca de turno:
- **Parte automática montada pelo servidor** — nunca aceita do cliente —, só com dados reais e o RBAC de quem entrega, recortada pelos residentes das áreas: sem área informada, as áreas pelas quais a pessoa responde agora — com várias, a entrega gera **uma passagem por área** (itens seguem o residente; observação geral vai para todas), e o próximo turno de cada área confirma a sua; área informada só se a pessoa responde por ela, salvo a coordenação (`escala:gerenciar`, 403 caso contrário); sem plantão/responsabilidade, a ILPI recortada pelo RBAC. Entra: alertas/pendências abertos da projeção (cuidados e doses entram como atividade, item a item), intercorrências abertas que ainda não são alerta (lidas direto da fonte, sem teto), atividades não concluídas desde o início do plantão ou nas últimas 24 h, o que for mais antigo (o que o turno herdou e segue pendente também passa adiante), e ausências ativas que ainda não são alerta de ausência prolongada. Títulos são registrados com até 255 caracteres.
- **Parte manual**: observações curtas (até 280 caracteres) com categoria (`assistencial | comportamento | familia_visitas | estrutura_materiais | outro`) e residente opcional — não é prontuário paralelo.
- **Recebimento**: o próximo turno vê as passagens entregues com a **situação atual de cada fonte** ("ainda aberto" / "resolvido desde então"), filtrada pela leitura de origem de quem consulta (itens sem acesso aparecem só como contagem), e confirma. Para alertas de intercorrência e de ausência prolongada, a situação vem direto da fonte (intercorrência estornada aparece como "registro estornado", não como resolvida; a correção vem no substituto, que é outro registro); nos demais, a mesma situação em outro estágio conta como aberta (documento que vencia e venceu; admissão/PAIS parados em outra etapa); se a regra não foi avaliada por inteiro para quem consulta (sem leitura da origem ou teto atingido), a situação fica em branco — não se afirma "resolvido". Quem entregou não confirma o próprio recebimento; duas confirmações simultâneas → uma vence, a outra recebe 409. Entregar pode encerrar o plantão no mesmo passo — escolha explícita (desmarcada por padrão) e só com `plantao:registrar`.
- Auditoria de quem passou/quando e quem recebeu/quando. Permissões `passagem_plantao:ler` (ilpi_admin, cuidador, enfermagem, médico, RT) e `passagem_plantao:registrar` (ilpi_admin, cuidador, enfermagem, RT). A visão ao vivo da UX-09 continua na mesma tela.

## Alertas e pendências

Decisão do responsável (26/09, #107): alertas são **projeção derivada**, calculada a cada consulta (`GET /api/central-alertas/`) a partir das fontes oficiais; não há job agendado, "ciente" nem dispensa, e o alerta some quando o problema é resolvido na tela de origem. A tabela legada `alertas` (001) e o CRUD `/api/alertas/` continuam `fail_closed`.

**Estado persistente (#123, migration 026) — substitui o antigo "sem tabela".** Três camadas, nunca duas verdades: a **fonte** determina se a situação existe; a **projeção** gera o alerta com id estável; o **estado** (`alerta_estados`) registra só o que a equipe fez. O estado nunca cria nem mantém alerta.
- Ciclo por episódio: novo (sem estado aberto) → `assumido` → `em_atendimento` → `resolvido`; ou `liberado` (devolve à equipe). Um estado aberto por alerta (índice único parcial: duas pessoas ao mesmo tempo → a segunda recebe 409 dizendo quem assumiu). Estados fechados ficam como histórico (`GET /central-alertas/historico`).
- **Resolução só pela fonte.** Não existe "resolver" manual. Na consulta da central, estado aberto cujo alerta a projeção não gera mais vira `resolvido` (encerramento `fonte`), auditado como `alerta_estados.resolvido_pela_fonte` (sem usuário: quem encerrou foi a fonte). Só entram regras avaliadas por inteiro nesta consulta — sem leitura da origem ou com teto atingido, a ausência do id não prova nada. O UPDATE é condicional (idempotente com consultas simultâneas). `encerrado_em` de um estado `resolvido` significa "detectado pela projeção". Se a situação voltar a existir (mesmo id), começa como novo episódio. Estado assumido depois do instante da projeção não é encerrado por ela (evita corrida com quem acabou de assumir).
- **Expirado sem registro ≠ resolvido (decisão #132, migration 028).** Em cuidados e doses sem registro, o alerta também deixa de existir quando o previsto sai da janela de 24 h da projeção. Se algo que estava na janela quando o alerta foi assumido saiu dela **ainda sem execução/administração**, o estado encerra como `expirado` (encerramento `janela`), auditado como `alerta_estados.expirado_sem_registro` — nunca como `resolvido`. `resolvido`/`fonte` fica só para quando a causa desapareceu por registro na origem. A atividade em si continua "prevista" (atraso nunca é persistido, D.2). A decisão é tomada na próxima consulta da central: se até lá a atividade foi registrada (mesmo tarde) ou cancelada com motivo — ações na origem —, o estado encerra como `resolvido`. Itens anteriores à janela de quando o alerta foi assumido não contam. A passagem não é afetada: cuidados e doses entram nela item a item, com a situação da própria atividade. Nada é apagado: o histórico mostra quem assumiu, quando e como encerrou.
- **Saída do residente ≠ resolvido (decisão #173, migration 038).** Residente com saída vigente (óbito, transferência, desligamento, retorno à família) deixa de gerar alertas (N2). Um estado aberto de alerta dele, ao sumir da projeção, encerra como `encerrado` (encerramento `saida`), auditado como `alerta_estados.encerrado_por_saida` — nunca como `resolvido` nem `expirado`: a saída vem antes da verificação da janela. Vale para as mesmas regras avaliadas por inteiro na consulta. O estorno da saída não reabre estados já encerrados: se a situação voltar a existir, começa um novo episódio. Estados encerrados como `resolvido`/`fonte` antes da 038 por causa de uma saída ficam como estão (o histórico não é reescrito).
- Assumir, iniciar atendimento e liberar exigem `alertas:assumir` (clínica, ILPI-only; `ilpi_admin` e os 5 institucionais) e o alerta presente na projeção do próprio usuário (RBAC por origem + situação existente; senão 404). Liberar: o titular ou quem tem `escala:gerenciar`. Responsabilidade operacional não bloqueia nem concede assumir (RBAC ≠ responsabilidade). A equipe vê "Assumido por …/Em atendimento por …" na central, no sino e no Início.

Destinatários: Administrador da ILPI (`alertas:ler`, migration 022) e, desde a Camada Operacional (#117, migration 023), os perfis institucionais `cuidador`, `enfermagem`, `medico`, `responsavel_tecnico` e `administrativo` (templates e clones). `platform_superuser` não recebe. `alertas` é módulo clínico; desde a #367 é editável no perfil local como os demais. **RBAC por origem:** cada regra só é calculada se a sessão também lê o módulo de origem; sem essa leitura a regra não existe para ela (nem contagem). `alertas:ler` sozinho não mostra todos os alertas da ILPI. Tenant sempre da sessão.

Origem de cada regra: admissão → `admissoes:ler`; documentos → `documentos:ler`; avaliação → `avaliacoes:ler`; grau → `grau_dependencia:ler`; PAIS → `planos_cuidados:ler`; cuidados sem registro → `plantao:ler`; doses sem registro → `plantao:ler` **e** `administracoes:ler` (decisão de produto #131: só quem tem permissão de medicação recebe informação/ação de medicação — `plantao:ler` sozinho não concede; o cuidador, "sem medicação" na 015, e o `ilpi_admin`, sem permissão de medicação, não veem o alerta de dose nem as doses previstas no Meu Plantão e na passagem); intercorrências → `intercorrencias:ler`; residente sem leito e leitos acima da capacidade → `quartos_leitos:ler`; ausência → `ausencias:ler`; acesso não utilizado → `funcionarios:ler`; escala insuficiente → `dimensionamento:ler`. Regras por residente ativo exigem também `residentes:ler`.

Contrato do item (#117):
- **Natureza** (`alerta | pendencia | informativo | atividade`) é independente da gravidade. Hoje só `alerta` (pede ação/atenção no plantão: doses e cuidados sem registro, intercorrências, ausência prolongada) e `pendencia` (algo a regularizar: admissão, documentos, avaliação, grau, PAIS, residente sem leito, leitos acima da capacidade, acesso não utilizado). A contagem traz totais por gravidade, por natureza e `total`.
- **Tempo:** `desde` é quando nasceu a situação de origem; `prazo` é quando vence/venceu e só existe quando o domínio fornece vencimento real (validade de documento, avaliação e grau; data final do PAIS; horário previsto de cuidado/dose). Validade por data D vale até o fim do dia D no fuso da ILPI (vence às 00:00 de D+1). Situação vencida tem `desde = prazo`. Sem origem confiável (`grau_ausente`, `pais_ausente`, `residente_sem_leito`, documento só "vencendo"), `desde` é nulo — não se inventa horário. `gerado_em` é metadado da resposta; "agora" é referência de apresentação do cliente e nunca é persistido nem enviado por item.
- **Ordem determinística:** gravidade (crítico, atenção, aviso) → alerta antes de pendência → mais atrasado/antigo (prazo vencido mais antigo; senão `desde` mais antigo) → itens só com prazo futuro, o que vence primeiro antes → sem tempo por último → desempate pelo id.
- **Id estável:** `regra:referência[:contexto]` (ROADMAP §16). Contexto quando a mesma entidade origina situações distintas: etapa na admissão parada, situação no PAIS parado; avaliação vencida é do grupo residente + tipo/instrumento (hash curto do texto; escala do catálogo agrupa por instrumento em qualquer grafia, #354), não da última avaliação. Recalcular não muda o id.
- **Localização operacional mínima:** `unidade`, `quarto`, `leito` e `local` ("Ala B · Quarto 12 · Leito A") do leito atualmente ocupado pelo residente do item, numa única consulta por requisição; nulos sem leito. A localização operacional mínima é atributo contextual do residente presente em um alerta já autorizado e não concede capacidade de consultar, listar ou gerenciar quartos e leitos. Não exige `quartos_leitos:ler`; por conservadorismo, segue o mesmo gate do nome do residente (`residentes:ler`).

Regras v1 e limiares (constantes em `backend/src/application/alertas.py`, exibidos na tela):
- Admissão e documentos: admissão sem transição há mais de 7 dias; documento obrigatório não validado (mesmo predicado da pendência de admissão); documento vencido ou que vence em até 30 dias.
- Avaliação, grau e PAIS: avaliação mais recente do par tipo/instrumento vencida sem outra válida; residente `Ativo` sem grau ativo ou com grau vencido; residente `Ativo` sem PAIS vigente (crítico); PAIS em ciclo sem mudança há mais de 7 dias; PAIS vigente com data final vencida.
- Plantão: cuidados e doses com horário já passado nas últimas 24 h e sem registro, agrupados por residente (doses são críticas); intercorrência grave aberta (crítica); intercorrência aberta há mais de 24 h.
- Ocupação e equipe: residente `Ativo` sem leito; leitos não inativos acima da capacidade licenciada (#361; institucional, sem residente, fora do Meu Plantão e da passagem de plantão); ausência sem retorno há mais de 7 dias; senha temporária não trocada há mais de 7 dias.

A janela de 24 h do plantão é recorte de período, não tolerância de atraso (D.2). Regras clínicas de valor (ex.: sinais vitais fora de faixa) não entram sem decisão própria. Notificação externa (e-mail, WhatsApp) e limiares configuráveis ficam fora da v1.

## Escala, plantão e responsabilidade operacional

Camada Operacional, Fase 2A (#120). O FacILPI sabe **quem responde por qual área agora** e quem respondia em qualquer instante do passado. Não é RH: sem folha, ponto, banco de horas ou cálculo salarial.

- **Área operacional** (`ala | setor | unidade | grupo`) é cadastrada por ILPI. `QuartoLeito.unidade` continua texto livre do leito e **não** é tratada como área. Leitos entram na área com vigência (`inicio_em`/`fim_em`); remover encerra a vigência, não apaga; um leito pertence a no máximo uma área ativa por vez. Os residentes de uma área derivam da ocupação atual dos seus leitos — fonte única, sem cópia.
- **Turno** é rótulo operacional com horas locais (pode cruzar a meia-noite).
- **Plantão real** é o que a pessoa efetivamente trabalha: ela inicia e encerra o próprio plantão (`plantao:registrar`); um em andamento por funcionário. O gestor (`escala:gerenciar`) pode encerrar um plantão esquecido aberto.
- **Responsabilidade** liga plantão, funcionário e área com vigência semiaberta `[inicio_em, fim_em)`. É append-only: a única alteração é gravar `fim_em` uma vez, com motivo (`fim_plantao | transferencia | ajuste`). Transferir encerra uma vigência e abre outra no mesmo instante — sem buraco nem sobreposição do mesmo par. Mais de um profissional pode responder pela mesma área (reforço). "Quem respondia no instante T" é sempre consultado pela vigência; eventos não copiam o nome do responsável.
- **Responsabilidade não é permissão.** Responder pela Ala B não abre nenhuma tela nem dado novo; RBAC continua sendo a única autorização. Contagem de residentes por área só aparece para quem lê residentes.
- **Escala planejada × plantão real** (#122, migration 025). A escala registra quem *deveria* trabalhar (funcionário, período — turno + data no fuso da ILPI ou horário explícito —, área opcional); o plantão real continua sendo quem *efetivamente* trabalhou. Quando o plantão nasce da própria escala, ela guarda o vínculo (`plantao_id`) e a responsabilidade nasce na área da escala. Tipos `regular | substituicao | cobertura`; situações `prevista | ausente | cancelada` — ausência e cancelamento exigem motivo e **nada é apagado**. Substituição simples: a original fica ausente e nasce uma escala `substituicao` no mesmo período e área (uma substituta válida por escala). Cobertura: escala extra ou plantão iniciado sem escala (aparece como "cobertura sem escala"). A mesma pessoa não tem duas escalas previstas sobrepostas; escala já cumprida não é alterada. O estado exibido (prevista, presente, realizada, não iniciada, ausente, substituída, cancelada) é derivado na hora, sem tolerância de atraso inventada. Faltas, trocas e redistribuição avançadas ficam para a Fase 8.
- Permissões (migration 024): `escala:ler` e `escala:gerenciar` (módulo operacional, não clínico, ILPI-only — o gestor pode repassá-las a perfis locais) e `plantao:registrar` (módulo `plantao`). Grants: `ilpi_admin` as três; cuidador, enfermagem e responsável técnico `escala:ler` + `plantao:registrar`; médico `escala:ler`. Tenant sempre da sessão; recurso de outra ILPI responde 404. Toda mutação é auditada.

### Dimensionamento da equipe (#362, migration 046)

Responde, por turno, se a escala planejada cobre a equipe mínima pedida pela regra da ILPI. **Avisa; nunca bloqueia a escala.**
- **Regra da ILPI, não do código (D2).** `regras_dimensionamento`: lista de requisitos (nome, categorias que contam, turnos, residentes por profissional para Grau I, II e III, mínimo). Uma versão ativa por ILPI; gravar outra deixa a anterior `substituida`, com data, e nada é editado nem apagado. Referência normativa e justificativa obrigatórias; autor da sessão; gravação auditada (`dimensionamento.regra_gravada`). Nenhum valor da RDC 502 está no código: proporções, categorias aceitas, unidade de contagem e arredondamento são **validados pelo RT contra o texto vigente**. Sem regra, a resposta é "não configurado" e não há alerta.
- **Residentes (D3/D4).** Conta residente `Ativo` com grau `ativo` de `graus_dependencia` (sempre confirmado por pessoa). Grau vencido conta e é informado. Sem grau confirmado, o residente fica fora da conta, é informado (`sem_grau`) e o resultado vem marcado como **parcial**. Nada é inferido.
- **Categoria (D5).** Tabela própria `funcionario_categorias` (uma linha por funcionário, mesma ILPI por FK composta; sem linha = sem categoria): `cuidador | tecnico_enfermagem | enfermeiro | outra | nao_assistencial`, com quem alterou e quando. `GET /api/dimensionamento/categorias` (`funcionarios:ler`) e `PUT /api/dimensionamento/categorias/{funcionario_id}` (`funcionarios:atualizar`; nulo limpa; auditada como `funcionario.categoria_assistencial`; outra ILPI → 404). Não é preenchida a partir de cargo/profissão e não concede permissão. Fica fora de `funcionarios` para não mudar o mapeamento do cadastro.
- **Escalados (D6).** Escala `prevista` (substituição e cobertura contam; ausente e cancelada não) do turno, cruzando o período do turno na data, no fuso da ILPI (turno pode atravessar a meia-noite). Cada funcionário conta uma vez, se a categoria dele está no requisito. Sem categoria e escala sem turno não contam e são informados. O plantão real aparece só como `presentes` no turno em curso.
- **Necessário:** `max(mínimo, ⌈Σ residentes do grau ÷ residentes por profissional do grau⌉)`, com fração exata e um único arredondamento para cima — regra a confirmar pelo RT.
- **Alerta `escala_insuficiente` (D7).** Crítico, natureza `alerta`, institucional (sem residente): turno de ontem ou de hoje ainda não encerrado com escalados abaixo do necessário. Id `escala_insuficiente:<data>:<turno>:<requisito>`. Some quando a escala passa a cobrir (resolvido pela fonte). Quando o turno acaba, o estado aberto vira `expirado` (`janela`), não "resolvido". Fora do Meu Plantão e da passagem de plantão.
- **Permissões (D10, ILPI-only, módulo `dimensionamento`):** `dimensionamento:ler` (Enfermagem, RT, Administrador da ILPI) para `GET /api/escala/dimensionamento?data=`, `GET /api/dimensionamento/regras` e o alerta; `dimensionamento:gerenciar` (só RT) para `POST /api/dimensionamento/regras`. Cuidador, médico e Platform Superuser não recebem.
- **Tela (#363).** Aba Escala → Dimensionamento, só com `dimensionamento:ler`: seletor de dia, necessário × escalado por turno e requisito, "Faltam N" no insuficiente, aviso de cálculo parcial e contagens (sem grau, grau vencido, sem categoria, escala sem turno). Formulário da regra só com `dimensionamento:gerenciar`, com aviso para conferir os valores contra a RDC 502 e nada pré-preenchido; histórico de versões só leitura. Categoria da equipe na mesma aba (`funcionarios:ler` vê, `funcionarios:atualizar` altera).

## IA e voz

IA pode apoiar entrada, organização e consulta, mas não deve tomar decisão clínica automaticamente. Entrada por voz futura deve preencher texto/estruturas sob confirmação humana, não executar conduta clínica por conta própria. Ditado (UX-01D, quando integrado): só reconhecimento no próprio aparelho, sem fallback para nuvem; o áudio não sai do dispositivo nem é armazenado; o texto é revisado antes de salvar.
