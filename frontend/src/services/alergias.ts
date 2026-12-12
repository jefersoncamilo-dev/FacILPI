import { api } from './api'

// Espelha AlergiaCreate/AlergiaResponse (backend/src/application/schemas.py) e o
// roteador backend/src/application/alergias.py (#344).
//
// Fonte oficial da alergia do residente. Não há edição nem exclusão: corrigir =
// inativar com motivo e registrar de novo. Tenant e autor vêm da sessão; o
// cliente nunca os envia. O texto `residentes.alergias` é anotação legada,
// só leitura.

export type TipoAlergia = 'medicamento' | 'alimento' | 'outro' | 'nenhuma_conhecida'
export type GravidadeAlergia = 'leve' | 'moderada' | 'grave' | 'desconhecida'

export const TIPOS_ALERGIA: { value: Exclude<TipoAlergia, 'nenhuma_conhecida'>; label: string }[] = [
  { value: 'medicamento', label: 'Medicamento' },
  { value: 'alimento', label: 'Alimento' },
  { value: 'outro', label: 'Outro' },
]

export const GRAVIDADES_ALERGIA: { value: GravidadeAlergia; label: string }[] = [
  { value: 'grave', label: 'Grave' },
  { value: 'moderada', label: 'Moderada' },
  { value: 'leve', label: 'Leve' },
  { value: 'desconhecida', label: 'Não se sabe' },
]

export interface Alergia {
  id: string
  residente_id: string
  tipo: TipoAlergia
  substancia: string | null
  gravidade: GravidadeAlergia | null
  reacao: string | null
  autor_id: string
  /** E1.7 (#374): nome de quem registrou (resolvido pelo backend). */
  autor_nome?: string | null
  created_at: string | null
  inativada_em: string | null
  inativada_por: string | null
  motivo_inativacao: string | null
  ativa: boolean
}

export interface AlergiaNova {
  residente_id: string
  tipo: TipoAlergia
  substancia?: string
  gravidade?: GravidadeAlergia
  reacao?: string
}

export function rotuloGravidade(g: GravidadeAlergia | null): string {
  return GRAVIDADES_ALERGIA.find(x => x.value === g)?.label ?? ''
}

/** Texto curto para cabeçalho e lista: "Dipirona (grave), Camarão". */
export function resumoAlergias(ativas: Alergia[]): string {
  if (ativas.some(a => a.tipo === 'nenhuma_conhecida')) return 'Nega alergias conhecidas'
  return ativas
    .filter(a => a.substancia)
    .map(a => (a.gravidade === 'grave' ? `${a.substancia} (grave)` : a.substancia))
    .join(', ')
}

export async function getAlergias(params: { residenteId?: string; incluirInativas?: boolean; skip?: number; limit?: number } = {}): Promise<Alergia[]> {
  const { data } = await api.get<Alergia[]>('/alergias/', {
    params: {
      residente_id: params.residenteId,
      incluir_inativas: params.incluirInativas || undefined,
      skip: params.skip,
      limit: params.limit ?? 500,
    },
  })
  return data
}

export async function registrarAlergia(payload: AlergiaNova): Promise<Alergia> {
  const { data } = await api.post<Alergia>('/alergias/', payload)
  return data
}

export async function inativarAlergia(id: string, motivo: string): Promise<Alergia> {
  const { data } = await api.post<Alergia>(`/alergias/${id}/inativar`, { motivo })
  return data
}
