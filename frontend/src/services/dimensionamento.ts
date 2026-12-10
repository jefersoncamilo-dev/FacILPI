import { api } from './api'

/**
 * Dimensionamento da equipe (#362/#363) — espelha backend/src/application/dimensionamento.py.
 *
 * A regra é dado da ILPI, gravada pelo RT: nenhum valor da RDC 502 vem do
 * código. A tela só mostra e envia; quem decide permissão, tenant e autoria é o backend.
 */
export type CategoriaAssistencial = 'cuidador' | 'tecnico_enfermagem' | 'enfermeiro' | 'outra' | 'nao_assistencial'
export type CategoriaDoRequisito = Exclude<CategoriaAssistencial, 'nao_assistencial'>
export type Grau = 'Grau I' | 'Grau II' | 'Grau III'

export const GRAUS: Grau[] = ['Grau I', 'Grau II', 'Grau III']

export const ROTULO_CATEGORIA: Record<CategoriaAssistencial, string> = {
  cuidador: 'Cuidador(a)',
  tecnico_enfermagem: 'Técnico(a) de enfermagem',
  enfermeiro: 'Enfermeiro(a)',
  outra: 'Outra assistencial',
  nao_assistencial: 'Não assistencial',
}
export const CATEGORIAS: CategoriaAssistencial[] = ['cuidador', 'tecnico_enfermagem', 'enfermeiro', 'outra', 'nao_assistencial']
export const CATEGORIAS_DO_REQUISITO: CategoriaDoRequisito[] = ['cuidador', 'tecnico_enfermagem', 'enfermeiro', 'outra']

export interface Requisito {
  nome: string
  categorias: CategoriaDoRequisito[]
  turno_ids: string[]
  residentes_por_profissional: Record<Grau, number>
  minimo: number
}

export interface Regra {
  id: string
  versao: number
  situacao: 'ativa' | 'substituida'
  requisitos: Requisito[]
  referencia_normativa: string
  justificativa: string
  criado_por: string
  criado_por_nome: string | null
  created_at: string | null
  substituida_em: string | null
}

export interface NovaRegra {
  requisitos: Requisito[]
  referencia_normativa: string
  justificativa: string
}

export interface ItemDimensionamento {
  requisito: string
  requisito_indice: number
  categorias: string[]
  turno_id: string
  turno_nome: string
  inicio: string
  fim: string
  necessario: number
  escalados: number
  sem_categoria: number
  faltam: number
  situacao: 'suficiente' | 'insuficiente'
  presentes: number | null
}

export interface Dimensionamento {
  data: string
  fuso: string
  configurado: boolean
  regra_versao: number | null
  referencia_normativa: string | null
  parcial: boolean
  residentes: { ativos: number; por_grau: Record<string, number>; sem_grau: number; graus_vencidos: number } | null
  itens: ItemDimensionamento[]
  escalas_sem_turno: number
  turnos_inativos: number
  gerado_em: string
}

export interface CategoriaFuncionario {
  funcionario_id: string
  funcionario_nome: string
  situacao: string
  categoria: CategoriaAssistencial | null
  atualizado_por: string | null
  atualizado_em: string | null
}

export const dimensionamentoApi = {
  doDia: (data?: string) =>
    api.get<Dimensionamento>('/escala/dimensionamento', { params: data ? { data } : {} }).then(r => r.data),
  regras: () => api.get<Regra[]>('/dimensionamento/regras').then(r => r.data),
  gravarRegra: (dados: NovaRegra) => api.post<Regra>('/dimensionamento/regras', dados).then(r => r.data),
  categorias: () => api.get<CategoriaFuncionario[]>('/dimensionamento/categorias').then(r => r.data),
  definirCategoria: (funcionarioId: string, categoria: CategoriaAssistencial | null) =>
    api.put<CategoriaFuncionario>(`/dimensionamento/categorias/${funcionarioId}`, { categoria }).then(r => r.data),
}
