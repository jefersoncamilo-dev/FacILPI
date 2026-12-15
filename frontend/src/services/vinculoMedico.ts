import { api } from './api'

/**
 * #383 (E2.2, P15): médico que acompanha a residente. Sem vínculo ativo, o
 * perfil Médico não abre a ficha/prontuário nem prescreve para ela.
 */
export interface VinculoMedico {
  id: string
  residente_id: string
  funcionario_id: string
  medico_nome: string | null
  situacao: 'ativo' | 'encerrado'
  criado_em: string | null
  encerrado_em: string | null
}

export interface MedicoDisponivel { funcionario_id: string; nome: string }

const BASE = '/vinculos-medicos/'

export const vinculoMedicoApi = {
  listar: (residente_id: string) => api.get<VinculoMedico[]>(BASE, { params: { residente_id } }).then(r => r.data),
  medicos: () => api.get<MedicoDisponivel[]>(`${BASE}medicos`).then(r => r.data),
  vincular: (residente_id: string, funcionario_id: string) =>
    api.post<VinculoMedico>(BASE, { residente_id, funcionario_id }).then(r => r.data),
  encerrar: (id: string) => api.post<VinculoMedico>(`${BASE}${id}/encerrar`).then(r => r.data),
}

/** O backend responde 403 com este código quando o Médico não acompanha a residente. */
export const SEM_VINCULO_MEDICO = 'SEM_VINCULO_MEDICO'
