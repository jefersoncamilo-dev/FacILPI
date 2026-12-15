import { api } from './api'

/**
 * Espelha backend/src/application/representacao_legal.py (pós-QA E4.3).
 * `detalhes` só vem para quem tem `representacao_legal:ler_detalhes` (Serviço
 * Social, RT e Gestor); a tela não esconde o que o backend não mandou.
 * P20: rótulos neutros, sem texto jurídico e sem selo de "interditado".
 */
export type SituacaoRepresentacao = 'nao_tem' | 'tem' | 'em_processo' | 'nao_informado'

export const ROTULO_SITUACAO_REPRESENTACAO: Record<SituacaoRepresentacao, string> = {
  nao_tem: 'Não tem representante legal',
  tem: 'Tem representante legal (curador)',
  em_processo: 'Em processo judicial',
  nao_informado: 'Não informado',
}

export const MARCACOES: { chave: keyof Representacao['responde']; campo: keyof NovaRepresentacao; rotulo: string }[] = [
  { chave: 'acompanhamento', campo: 'responde_acompanhamento', rotulo: 'Acompanhamento junto à instituição' },
  { chave: 'beneficios', campo: 'responde_beneficios', rotulo: 'Benefícios e rendimentos' },
  { chave: 'bancario', campo: 'responde_bancario', rotulo: 'Assuntos bancários' },
  { chave: 'saude', campo: 'acompanha_saude', rotulo: 'Familiar que acompanha a saúde' },
]

/** Tipos de documento da representação (mesma lista do backend). */
export const TIPOS_DOCUMENTO_REPRESENTACAO = [
  'Termo ou certidão de curatela', 'Decisão judicial', 'Procuração', 'Documento do curador', 'Laudo de deficiência',
]

export interface Representacao {
  id: string
  residente_id: string
  situacao: SituacaoRepresentacao
  registro: 'vigente' | 'encerrada'
  curador: { id: string; nome: string; parentesco: string | null } | null
  responde: { acompanhamento: boolean; beneficios: boolean; bancario: boolean; saude: boolean }
  criado_em: string
  criado_por_nome: string | null
  encerrado_em: string | null
  encerrado_por_nome: string | null
  substitui_id: string | null
  detalhes: {
    data_decisao: string | null
    vara_comarca: string | null
    numero_processo: string | null
    observacoes: string | null
    documento: { id: string; tipo: string; situacao: string; arquivo_presente: boolean } | null
  } | null
}

export interface LeituraRepresentacao {
  vigente: Representacao | null
  historico: Representacao[]
  detalhes_visiveis: boolean
}

export interface NovaRepresentacao {
  situacao: SituacaoRepresentacao
  curador_familiar_id?: string | null
  responde_acompanhamento: boolean
  responde_beneficios: boolean
  responde_bancario: boolean
  acompanha_saude: boolean
  data_decisao?: string | null
  vara_comarca?: string | null
  numero_processo?: string | null
  observacoes?: string | null
  documento_id?: string | null
}

/** "Responde por: benefícios e rendimentos, assuntos bancários." */
export function quemRespondePorQue(r: Representacao): string {
  const itens = MARCACOES.filter(m => r.responde[m.chave]).map(m => m.rotulo.toLowerCase())
  return itens.join(', ')
}

export const representacaoApi = {
  ler: (residenteId: string) =>
    api.get<LeituraRepresentacao>(`/residentes/${residenteId}/representacao-legal`).then(r => r.data),
  registrar: (residenteId: string, dados: NovaRepresentacao) =>
    api.post<Representacao>(`/residentes/${residenteId}/representacao-legal`, dados).then(r => r.data),
}
