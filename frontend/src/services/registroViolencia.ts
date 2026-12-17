import { api } from './api'

/**
 * Espelha backend/src/application/registro_violencia.py (pós-QA E4.5).
 * Acesso só Serviço Social, Psicologia e RT; cada leitura gera auditoria no
 * backend. Registro não se edita: correção é estorno com motivo.
 */
export type TipoViolencia = 'fisica' | 'psicologica' | 'financeira' | 'institucional' | 'outra'

export const TIPOS_VIOLENCIA: { valor: TipoViolencia; rotulo: string }[] = [
  { valor: 'fisica', rotulo: 'Física' },
  { valor: 'psicologica', rotulo: 'Psicológica' },
  { valor: 'financeira', rotulo: 'Financeira' },
  { valor: 'institucional', rotulo: 'Institucional' },
  { valor: 'outra', rotulo: 'Outra' },
]

export interface RegistroViolencia {
  id: string
  residente_id: string
  tipo: TipoViolencia
  tipo_outro: string | null
  ocorrido_em: string | null
  houve_denuncia: boolean
  denuncia_detalhe: string | null
  observacao: string
  autor_nome: string
  created_at: string
  estornado_em: string | null
  motivo_estorno: string | null
  /** Revalidação 16/12: o backend decide (quem registrou ou a RT); a tela só esconde o botão. */
  pode_estornar?: boolean
}

export interface NovoRegistroViolencia {
  tipo: TipoViolencia
  tipo_outro?: string | null
  ocorrido_em?: string | null
  houve_denuncia: boolean
  denuncia_detalhe?: string | null
  observacao: string
}

export const rotuloTipoViolencia = (r: Pick<RegistroViolencia, 'tipo' | 'tipo_outro'>) =>
  r.tipo === 'outra' && r.tipo_outro ? `Outra: ${r.tipo_outro}` : TIPOS_VIOLENCIA.find(t => t.valor === r.tipo)?.rotulo ?? r.tipo

const url = (residenteId: string) => `/residentes/${residenteId}/registro-violencia`

export const registroViolenciaApi = {
  listar: (residenteId: string) => api.get<RegistroViolencia[]>(url(residenteId)).then(r => r.data),
  registrar: (residenteId: string, dados: NovoRegistroViolencia) =>
    api.post<RegistroViolencia>(url(residenteId), dados).then(r => r.data),
  estornar: (residenteId: string, id: string, motivo: string) =>
    api.post<RegistroViolencia>(`${url(residenteId)}/${id}/estornar`, { motivo }).then(r => r.data),
}
