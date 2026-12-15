import { api } from './api'

/** Espelha backend/src/application/complementares.py (atendimentos por área). */
export interface Atendimento {
  id: string
  residente_id: string
  ocorrido_em: string
  evolucao: string
  autor_nome: string
  estornado_em: string | null
  motivo_estorno: string | null
}

export const atendimentosApi = {
  doResidente: (area: string, residenteId: string) =>
    api.get<Atendimento[]>(`/multidisciplinar/${area}`, { params: { residente_id: residenteId } }).then(r => r.data),
}
