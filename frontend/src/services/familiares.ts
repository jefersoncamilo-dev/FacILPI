import { api } from './api'
import type { Familiar } from '../components/prontuario/FamiliaresResidente'

/** Familiares de um residente (mesma consulta do cartão Familiares). */
export const familiaresApi = {
  doResidente: (residenteId: string) =>
    api.get<Familiar[]>('/familiares/', { params: { residente_id: residenteId } }).then(r => r.data || []),
}

const normal = (t?: string | null) => (t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

/**
 * Contato principal: quem a Responsabilidade marca como "principal" ou
 * "responsável" (mesmo critério do atalho da representação legal, E4.3);
 * sem marcação, o primeiro familiar com telefone.
 */
export function contatoPrincipal(familiares: Familiar[]): Familiar | null {
  const marcado = familiares.find(f => /principal|responsavel/.test(normal(f.tipo_responsabilidade)))
  return marcado ?? familiares.find(f => f.telefone) ?? null
}
