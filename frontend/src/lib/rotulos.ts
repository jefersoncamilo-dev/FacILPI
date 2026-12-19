/**
 * Rótulos de exibição (UX-11 / #101). Valores de contrato continuam como o
 * backend grava ("Em admissao", "em_elaboracao", "planos_cuidados:ler"); aqui
 * só se decide como aparecem na tela, acentuados e legíveis. Valor sem rótulo
 * conhecido aparece como veio (texto livre, como a classificação de uma
 * avaliação, nunca é reescrito).
 */

const SITUACAO_RESIDENTE: Record<string, string> = {
  'Em admissao': 'Em admissão',
  'Pre-admissao': 'Pré-admissão',
  // N2 (#171): situações de quem saiu da ILPI.
  'Retornou a familia': 'Retornou à família',
}

/** Situação do residente (campo `Residente.situacao`). */
export function rotuloSituacaoResidente(valor?: string | null): string {
  if (!valor) return '—'
  return SITUACAO_RESIDENTE[valor] ?? valor
}

const SITUACAO_EVENTO: Record<string, string> = {
  ativo: 'Ativo', ativa: 'Ativa', inativa: 'Inativa', substituido: 'Substituído', revogado: 'Revogado',
  aberta: 'Aberta', encerrada: 'Encerrada', cancelada: 'Cancelada', prevista: 'Prevista',
  rascunho: 'Rascunho', em_elaboracao: 'Em elaboração', em_revisao: 'Em revisão', aprovado: 'Aprovado',
  vigente: 'Vigente', encerrado: 'Encerrado',
  executada: 'Executada', administrada: 'Administrada', recusada: 'Recusada', omitida: 'Omitida',
  alocacao: 'Alocação', transferencia: 'Transferência', liberacao: 'Liberação',
  hospitalizacao: 'Hospitalização', saida_temporaria: 'Saída temporária',
  obito: 'Óbito', desligamento: 'Desligamento', retorno_familia: 'Retorno à família',
}

/** Situação/resultado de um evento da linha do tempo do prontuário. */
export function rotuloSituacaoEvento(valor?: string | null): string {
  if (!valor) return ''
  return SITUACAO_EVENTO[valor] ?? valor
}

const MODULO: Record<string, string> = {
  admissoes: 'Admissões', administracoes: 'Administração de medicamentos', agenda: 'Agenda', alergias: 'Alergias',
  alertas: 'Central de Alertas', auditoria: 'Auditoria', ausencias: 'Ausências e hospitalizações',
  avaliacoes: 'Avaliações e escalas', balanco_hidrico: 'Balanço hídrico', configuracoes: 'Configurações', dimensionamento: 'Dimensionamento da equipe',
  documentos: 'Documentos', doses_previstas: 'Doses previstas', escala: 'Escala', estoque: 'Estoque',
  execucoes: 'Execução de cuidados', familiares: 'Familiares', financeiro: 'Mensalidades', funcionarios: 'Funcionários',
  grau_dependencia: 'Grau de dependência', ilpis: 'Dados da instituição', intercorrencias: 'Intercorrências',
  medicamentos: 'Cadastro de medicamentos', ocorrencias: 'Cuidados previstos', passagem_plantao: 'Passagem de plantão',
  perfis: 'Perfis', permissoes: 'Permissões', pia: 'PIA', planos_cuidados: 'Plano de cuidados',
  plantao: 'Meu Plantão e rotina', portal_familia: 'Portal da família', prescricoes: 'Prescrições',
  programacoes: 'Cuidados programados', quartos_leitos: 'Quartos e leitos', representacao_legal: 'Representação legal', anamnese_social: 'Anamnese social', registro_violencia: 'Registro restrito de violência',
  residentes: 'Residentes',
  sinais_vitais: 'Sinais vitais', tarefas: 'Tarefas', usuarios: 'Usuários',
  'multidisciplinar.enfermagem': 'Enfermagem (atendimentos)', 'multidisciplinar.fisioterapia': 'Fisioterapia',
  'multidisciplinar.nutricao': 'Nutrição', 'multidisciplinar.psicologia': 'Psicologia',
  'multidisciplinar.servico_social': 'Serviço Social',
}

const ACAO: Record<string, string> = {
  ler: 'Ver', criar: 'Cadastrar', atualizar: 'Editar', inativar: 'Inativar', anexar: 'Anexar',
  aprovar: 'Aprovar', revisar: 'Revisar', encerrar: 'Encerrar', cancelar: 'Cancelar', corrigir: 'Corrigir',
  validar: 'Validar', ativar: 'Ativar', suspender: 'Suspender', avancar: 'Avançar', concluir: 'Concluir',
  reabrir: 'Reabrir', atribuir_perfil: 'Atribuir perfil', atribuir_permissao: 'Atribuir permissões',
  redefinir_senha: 'Redefinir senha', vincular_usuario: 'Vincular usuário', gerenciar: 'Gerenciar', registrar: 'Registrar',
  assumir: 'Assumir', movimentar: 'Movimentar', publicar: 'Publicar', confirmar_alerta: 'Confirmar alerta',
  registrar_saida: 'Registrar saída', estornar_saida: 'Estornar saída', ler_detalhes: 'Ver processo e documentos',
  propor: 'Propor', fechar: 'Fechar',
}

const semSublinhado = (valor: string) => valor.replace(/_/g, ' ')

/** Módulo do catálogo de permissões (`Permissao.modulo`). */
export function rotuloModulo(modulo: string): string {
  return MODULO[modulo] ?? semSublinhado(modulo)
}

/** Ação do catálogo de permissões (`Permissao.acao`). */
export function rotuloAcao(acao: string): string {
  return ACAO[acao] ?? semSublinhado(acao)
}
