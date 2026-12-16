import { api } from './api'
import { fusoIlpi } from '../lib/tempo'

/**
 * Cuidados programados (M12 / #185) sobre o backend de rotina já existente
 * (`/programacoes-cuidado`, `/ocorrencias-cuidado`). Programação não é
 * execução: aqui só se cria a agenda e se cancela ocorrência prevista; a
 * execução continua no Meu Plantão. O backend materializa as ocorrências no
 * horizonte G1 e é a autoridade de RBAC e tenant.
 */
export type Prioridade = 'baixa' | 'media' | 'alta'

export interface Programacao {
  id: string
  residente_id: string
  plano_id: string
  intervencao_id: string
  horarios: string[]
  timezone: string
  vigencia_inicio: string
  vigencia_fim: string | null
  perfil_responsavel: string | null
  prioridade: Prioridade
  situacao: string
}

export interface Ocorrencia {
  id: string
  residente_id: string
  programacao_id: string
  intervencao_id: string
  previsto_em: string
  situacao: string
  pendente: boolean
  motivo_cancelamento: string | null
}

export interface ProgramacaoNova {
  plano_id: string
  intervencao_id: string
  horarios: string[]
  timezone: string
  vigencia_inicio: string
  vigencia_fim?: string
  perfil_responsavel?: string
  prioridade: Prioridade
}

/** E3.5: horários escritos na intervenção ("08:00 e 20:00", "8h") viram HH:MM. */
export function horariosDoTexto(texto: string | null | undefined): string[] {
  if (!texto) return []
  const achados = new Set<string>()
  for (const m of texto.matchAll(/\b([01]?\d|2[0-3])(?::([0-5]\d)|h([0-5]\d)?(?![a-zà-ú]))/gi)) {
    achados.add(`${m[1].padStart(2, '0')}:${m[2] ?? m[3] ?? '00'}`)
  }
  return [...achados].sort()
}

/** E3.5: prioridade escrita na intervenção ("Alta", "média") vira a da lista. */
export function prioridadeDoTexto(texto: string | null | undefined): Prioridade | null {
  const t = (texto || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase()
  return t === 'alta' || t === 'media' || t === 'baixa' ? t : null
}

export const ROTULO_PRIORIDADE: Record<Prioridade, string> = { baixa: 'Baixa', media: 'Média', alta: 'Alta' }

export function timezoneLocal() {
  // E1.1 (#371): fuso da ILPI, nunca o do navegador. O backend ignora este campo e usa o da ILPI.
  return fusoIlpi()
}

export const cuidadosApi = {
  criar: async (dados: ProgramacaoNova) => (await api.post<Programacao>('/programacoes-cuidado/', dados)).data,
  /** E5.2: várias intervenções do mesmo PAIS de uma vez; tudo ou nada. */
  criarLote: async (itens: ProgramacaoNova[]) => (await api.post<Programacao[]>('/programacoes-cuidado/lote', { itens })).data,
  listar: async () => (await api.get<Programacao[]>('/programacoes-cuidado/', { params: { limit: 500 } })).data,
  /** E3.5: o que já está programado neste PAIS (para marcar e não duplicar). */
  doPlano: async (planoId: string) =>
    (await api.get<Programacao[]>('/programacoes-cuidado/', { params: { plano_id: planoId, limit: 500 } })).data,
  ocorrencias: async (desde: string, ate: string) =>
    (await api.get<Ocorrencia[]>('/ocorrencias-cuidado/', { params: { desde, ate, limit: 500 } })).data,
  cancelarOcorrencia: async (id: string, motivo: string) =>
    (await api.post<Ocorrencia>(`/ocorrencias-cuidado/${id}/cancelar`, { motivo })).data,
}
