import { api } from './api'

/**
 * Espelha o PAIS (backend/src/application/pais.py e schemas PlanoCuidados*,
 * Necessidade*, Meta*, Intervencao*) — UX-07 / #80. A máquina de estados é a
 * do backend; a tela só oferece a próxima ação válida e deixa o servidor decidir.
 *
 *   rascunho → em_elaboracao → em_revisao → aprovado → vigente → encerrado
 *   (aprovado/vigente geram nova versão; ao ativar, a anterior vira substituído)
 *
 * Conteúdo (necessidades, metas, intervenções) só muda em rascunho ou em
 * elaboração; depois, só por nova versão. Aprovar exige ao menos uma
 * necessidade, uma meta e uma intervenção ativas. Revisar e aprovar registram
 * quem revisou/aprovou e quando (o momento da ação). Uma nova versão só entra
 * em vigência depois que a vigente é encerrada (test_d1_pais::test_11).
 */
export type SituacaoPais = 'rascunho' | 'em_elaboracao' | 'em_revisao' | 'aprovado' | 'vigente' | 'encerrado' | 'substituido'

export const CICLO: SituacaoPais[] = ['rascunho', 'em_elaboracao', 'em_revisao', 'aprovado', 'vigente']

export const ROTULO_PAIS: Record<SituacaoPais, string> = {
  rascunho: 'Rascunho',
  em_elaboracao: 'Em elaboração',
  em_revisao: 'Em revisão',
  aprovado: 'Aprovado',
  vigente: 'Vigente',
  encerrado: 'Encerrado',
  substituido: 'Substituído',
}

export const EDITAVEL: SituacaoPais[] = ['rascunho', 'em_elaboracao']
export const TERMINAIS_PAIS: SituacaoPais[] = ['encerrado', 'substituido']

export interface Necessidade { id: string; descricao: string; categoria: string | null; gravidade: string | null; evidencias: string | null; origem: string; situacao: 'ativa' | 'inativa' }
export interface Meta { id: string; descricao: string; necessidade_id?: string | null; indicador: string | null; valor_esperado: string | null; prazo: string | null; responsavel_funcionario_id: string | null; responsavel_nome?: string | null; situacao: 'ativa' | 'inativa' }
/** E3.6 (P18 padrão): gravidade e prioridade do PAIS só com os valores que já existiam. */
export const NIVEIS_PAIS = [
  { valor: 'baixa', rotulo: 'Baixa' }, { valor: 'media', rotulo: 'Média' }, { valor: 'alta', rotulo: 'Alta' },
] as const

/** Rótulo do nível; texto anterior à lista aparece como foi escrito, marcado como não classificado. */
export function rotuloNivel(valor: string | null | undefined): string | null {
  if (!valor) return null
  const chave = valor.normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase()
  return NIVEIS_PAIS.find(n => n.valor === chave)?.rotulo ?? `"${valor}" (anotação anterior, não classificada)`
}

// #417 (P18, decisão do PO): frequência, perfil responsável (só equipe técnica)
// e refeição saem de lista fixa. O valor gravado é a chave; a tela mostra o rótulo.
export const FREQUENCIAS_PAIS = [
  { valor: 'diaria', rotulo: 'Diária' }, { valor: 'semanal', rotulo: 'Semanal' }, { valor: 'quinzenal', rotulo: 'Quinzenal' },
  { valor: 'mensal', rotulo: 'Mensal' }, { valor: 'trimestral', rotulo: 'Trimestral' }, { valor: 'sob_demanda', rotulo: 'Sob demanda' },
] as const
export const PERFIS_RESPONSAVEIS_PAIS = [
  { valor: 'enfermagem', rotulo: 'Enfermagem' }, { valor: 'medico', rotulo: 'Médico' }, { valor: 'responsavel_tecnico', rotulo: 'RT' },
  { valor: 'fisioterapeuta', rotulo: 'Fisioterapia' }, { valor: 'nutricionista', rotulo: 'Nutrição' },
  { valor: 'psicologo', rotulo: 'Psicologia' }, { valor: 'assistente_social', rotulo: 'Serviço Social' },
] as const
export const REFEICOES_PAIS = [
  { valor: 'DESJEJUM', rotulo: 'Desjejum' }, { valor: 'COLACAO', rotulo: 'Colação' }, { valor: 'ALMOCO', rotulo: 'Almoço' },
  { valor: 'LANCHE_TARDE', rotulo: 'Lanche da tarde' }, { valor: 'JANTAR', rotulo: 'Jantar' }, { valor: 'CEIA', rotulo: 'Ceia' },
] as const

/** Rótulo da lista; texto anterior à lista aparece como foi escrito. */
function rotuloDaLista(lista: readonly { valor: string; rotulo: string }[], valor: string | null | undefined): string | null {
  if (!valor) return null
  return lista.find(o => o.valor === valor)?.rotulo ?? valor
}
export const rotuloFrequencia = (v: string | null | undefined) => rotuloDaLista(FREQUENCIAS_PAIS, v)
export const rotuloPerfilResponsavel = (v: string | null | undefined) => rotuloDaLista(PERFIS_RESPONSAVEIS_PAIS, v)
export const rotuloRefeicao = (v: string | null | undefined) => rotuloDaLista(REFEICOES_PAIS, v)

export interface Intervencao {
  id: string; descricao: string; necessidade_id: string | null; frequencia: string | null; horario: string | null
  perfil_responsavel: string | null; profissional_designado_id: string | null; prioridade: string | null; instrucoes: string | null; situacao: 'ativa' | 'inativa'
  refeicao?: string | null
  /** S6.2 (#466): tipo do cuidado; decide os campos rápidos do registro. */
  tipo_cuidado?: string | null
}

export interface Plano {
  id: string
  residente_id: string
  versao: number
  objetivos: string | null
  data_inicial: string
  data_final: string | null
  situacao: SituacaoPais
  revisor_funcionario_id: string | null
  aprovador_funcionario_id: string | null
  // E2.3 (#381): nomes vindos do backend; quem vê o plano vê quem revisou e aprovou.
  revisor_nome?: string | null
  aprovador_nome?: string | null
  // #473: registro profissional do aprovador no ato da aprovação ("COREN 123456/SP").
  aprovador_registro?: string | null
  revisado_em: string | null
  aprovado_em: string | null
  motivo_encerramento: string | null
  encerrado_em: string | null
  anterior_id: string | null
  motivo_versao: string | null
  superseded_by: string | null
  // Revalidação 16/12: versão seguinte já criada (bifurcação bloqueada no backend).
  sucessora_id?: string | null
  sucessora_versao?: number | null
  created_at: string | null
  necessidades: Necessidade[]
  metas: Meta[]
  intervencoes: Intervencao[]
}

export type TipoItem = 'necessidades' | 'metas' | 'intervencoes'

const BASE = '/planos-cuidados/'

export const paisApi = {
  listar: () => api.get<Plano[]>(BASE, { params: { limit: 500 } }).then(r => r.data),
  obter: (id: string) => api.get<Plano>(`${BASE}${id}`).then(r => r.data),
  criar: (dados: { residente_id: string; data_inicial: string; data_final?: string; objetivos?: string }) =>
    api.post<Plano>(BASE, dados).then(r => r.data),
  iniciarElaboracao: (id: string) => api.patch<Plano>(`${BASE}${id}`, { situacao: 'em_elaboracao' }).then(r => r.data),
  // E2.3 (#381): revisão e aprovação gravam quem está logado; não há nome a escolher.
  revisar: (id: string) => api.post<Plano>(`${BASE}${id}/revisar`).then(r => r.data),
  aprovar: (id: string) => api.post<Plano>(`${BASE}${id}/aprovar`).then(r => r.data),
  ativar: (id: string) => api.post<Plano>(`${BASE}${id}/ativar`, {}).then(r => r.data),
  novaVersao: (id: string, motivo: string) => api.post<Plano>(`${BASE}${id}/nova-versao`, { motivo }).then(r => r.data),
  encerrar: (id: string, motivo: string, funcionario_id: string) =>
    api.post<Plano>(`${BASE}${id}/encerrar`, { motivo, funcionario_id }).then(r => r.data),
  adicionar: (id: string, tipo: TipoItem, dados: Record<string, string>) =>
    api.post(`${BASE}${id}/${tipo}`, dados).then(r => r.data),
  inativar: (id: string, tipo: TipoItem, itemId: string) =>
    api.patch(`${BASE}${id}/${tipo}/${itemId}`, { situacao: 'inativa' }).then(r => r.data),
}

/** E5.2 (P24): proposta da equipe multidisciplinar; só entra no plano com o aceite da RT. */
export type TipoProposta = 'meta' | 'intervencao'
export type SituacaoProposta = 'pendente' | 'aceita' | 'recusada'
export interface PropostaPais {
  id: string
  residente_id: string
  tipo: TipoProposta
  descricao: string
  justificativa: string | null
  indicador: string | null
  valor_esperado: string | null
  prazo: string | null
  frequencia: string | null
  horario: string | null
  perfil_responsavel: string | null
  instrucoes: string | null
  autor_nome: string
  autor_perfil: string | null
  created_at: string
  situacao: SituacaoProposta
  decidido_por_nome: string | null
  decidido_em: string | null
  motivo_decisao: string | null
  plano_destino_id: string | null
}
export type PropostaNova = { residente_id: string; tipo: TipoProposta; descricao: string } & Partial<Record<
  'justificativa' | 'indicador' | 'valor_esperado' | 'prazo' | 'frequencia' | 'horario' | 'perfil_responsavel' | 'instrucoes', string>>

export const propostasApi = {
  listar: (residenteId: string) =>
    api.get<PropostaPais[]>('/pais-propostas/', { params: { residente_id: residenteId } }).then(r => r.data),
  propor: (dados: PropostaNova) => api.post<PropostaPais>('/pais-propostas/', dados).then(r => r.data),
  aceitar: (id: string) => api.post<PropostaPais>(`/pais-propostas/${id}/aceitar`).then(r => r.data),
  recusar: (id: string, motivo: string) => api.post<PropostaPais>(`/pais-propostas/${id}/recusar`, { motivo }).then(r => r.data),
}

/** Próxima ação do ciclo para cada situação, com a permissão que o backend exige. */
export const PROXIMA_ACAO: Partial<Record<SituacaoPais, {
  acao: 'iniciar' | 'revisar' | 'aprovar' | 'ativar'; rotulo: string; sucesso: string; permissao: string
}>> = {
  rascunho: { acao: 'iniciar', rotulo: 'Iniciar elaboração', sucesso: 'Elaboração iniciada.', permissao: 'planos_cuidados:atualizar' },
  em_elaboracao: { acao: 'revisar', rotulo: 'Registrar revisão', sucesso: 'Revisão registrada.', permissao: 'planos_cuidados:revisar' },
  em_revisao: { acao: 'aprovar', rotulo: 'Registrar aprovação', sucesso: 'Aprovação registrada.', permissao: 'planos_cuidados:aprovar' },
  aprovado: { acao: 'ativar', rotulo: 'Colocar em vigência', sucesso: 'Plano em vigência.', permissao: 'planos_cuidados:aprovar' },
}
