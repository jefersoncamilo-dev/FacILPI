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
  /** 049 (#373, E1.6/P6): faixas de sinais vitais; null = sem faixas. */
  limites_sinais_vitais: LimitesSinais | null
  /** 055 (E4.2, P19): requisitos da admissão; null = a ILPI ainda não definiu. */
  documentos_obrigatorios_admissao: string[] | null
  escalas_obrigatorias_admissao: string[] | null
  grau_obrigatorio_admissao: boolean | null
  /** S6.3 (#465): hora de início do período de 24 h do balanço; null = 07:00. */
  balanco_hidrico_hora_inicio: number | null
  /** Medidas rápidas da casa (copo, xícara) com o volume em mL; null = nenhuma. */
  balanco_hidrico_medidas: { nome: string; volume_ml: number }[] | null
}

/** Espelha ``sinais_limites.FaixaSinal`` (backend). Campo ausente = sem limite. */
export interface FaixaSinal {
  minimo_possivel?: number | null
  maximo_possivel?: number | null
  alerta_abaixo_de?: number | null
  alerta_acima_de?: number | null
}

export interface LimitesSinais {
  temperatura?: FaixaSinal | null
  pressao_sistolica?: FaixaSinal | null
  pressao_diastolica?: FaixaSinal | null
  frequencia_cardiaca?: FaixaSinal | null
  frequencia_respiratoria?: FaixaSinal | null
  saturacao?: FaixaSinal | null
  glicemia?: FaixaSinal | null
  pa_invertida?: 'bloquear' | 'avisar' | null
}

export const configuracoesApi = {
  ler: () => api.get<Configuracoes>('/configuracoes/').then(r => r.data),
  salvar: (dados: Partial<Configuracoes>) => api.put<Configuracoes>('/configuracoes/', dados).then(r => r.data),
}
