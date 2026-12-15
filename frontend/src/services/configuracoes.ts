import { api } from './api'

export interface Configuracoes {
  id: string
  razao_social: string
  cnpj: string | null
  situacao: string
  nome_fantasia: string | null
  endereco: string | null
  municipio: string | null
  uf: string | null
  telefone: string | null
  email: string | null
  responsavel_legal: string | null
  responsavel_tecnico: string | null
  capacidade: number | null
  licenca_sanitaria: string | null
  validade_licenca: string | null
  fuso_horario: string | null
  /** 048 (#372, P5): janela de tolerância em minutos; vazio = não configurada (sem checagem). */
  janela_dose_antes_min: number | null
  janela_dose_depois_min: number | null
  janela_cuidado_antes_min: number | null
  janela_cuidado_depois_min: number | null
}

export const configuracoesApi = {
  ler: () => api.get<Configuracoes>('/configuracoes/').then(r => r.data),
  salvar: (dados: Partial<Configuracoes>) => api.put<Configuracoes>('/configuracoes/', dados).then(r => r.data),
}
