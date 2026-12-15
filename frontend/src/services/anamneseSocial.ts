import { api } from './api'

/**
 * Espelha backend/src/application/anamnese_social.py (pós-QA E4.4).
 * Versionada como o PIA: salvar cria a versão seguinte; a anterior fica.
 * Autor, data e registro no conselho (CRESS) vêm do backend.
 */
export const CAMPOS_ANAMNESE = [
  ['com_quem_residia', 'Com quem residia'],
  ['motivo_acolhimento', 'Motivo do acolhimento'],
  ['habitos', 'Hábitos e rotina'],
  ['observacao_cognitiva', 'Observação cognitiva'],
  ['acompanhamento_medico', 'Acompanhamento médico'],
  ['consideracoes', 'Considerações do Serviço Social'],
] as const

export type CampoAnamnese = (typeof CAMPOS_ANAMNESE)[number][0]
export type ConteudoAnamnese = Record<CampoAnamnese, string | null>

export interface VersaoAnamnese extends ConteudoAnamnese {
  id: string
  residente_id: string
  versao: number
  autor_nome: string
  autor_registro: string | null
  created_at: string
}

export const anamneseApi = {
  versoes: (residenteId: string) =>
    api.get<VersaoAnamnese[]>(`/residentes/${residenteId}/anamnese-social`).then(r => r.data),
  registrar: (residenteId: string, dados: Partial<ConteudoAnamnese>) =>
    api.post<VersaoAnamnese>(`/residentes/${residenteId}/anamnese-social`, dados).then(r => r.data),
  /** E4.6: identificação do residente para o cabeçalho da ficha impressa. */
  residente: (residenteId: string) =>
    api.get<{ id: string; nome: string; data_nascimento?: string | null }>(`/residentes/${residenteId}`).then(r => r.data),
}
