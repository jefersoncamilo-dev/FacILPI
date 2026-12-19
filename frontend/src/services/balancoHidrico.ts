import { api } from './api'

// S6.4 (#467): cliente do balanço hídrico (backend #465). Tenant, autor e quem fecha
// vêm da sessão; a tela nunca envia volume de medida rápida (o servidor põe o configurado).

export type TipoLiquido = 'entrada' | 'saida'

export const VIAS: Record<TipoLiquido, { valor: string; rotulo: string }[]> = {
  entrada: [
    { valor: 'oral', rotulo: 'Oral' },
    { valor: 'enteral', rotulo: 'Sonda (enteral)' },
    { valor: 'parenteral', rotulo: 'Soro (parenteral)' },
    { valor: 'outra', rotulo: 'Outra' },
  ],
  saida: [
    { valor: 'diurese', rotulo: 'Urina' },
    { valor: 'evacuacao', rotulo: 'Fezes' },
    { valor: 'vomito', rotulo: 'Vômito' },
    { valor: 'drenagem', rotulo: 'Dreno' },
    { valor: 'outra', rotulo: 'Outra' },
  ],
}

export const ROTULO_TURNO: Record<string, string> = { manha: 'Manhã', tarde: 'Tarde', noite: 'Noite' }

export function rotuloVia(tipo: string, via: string): string {
  return VIAS[tipo as TipoLiquido]?.find(v => v.valor === via)?.rotulo ?? via
}

/** D10: trava de digitação (não faixa clínica); acima de 1.000 mL a tela pede confirmação. */
export const VOLUME_MAXIMO_ML = 5000
export const VOLUME_CONFIRMAR_ML = 1000

export interface MedidaRapida { nome: string; volume_ml: number }

export interface RegistroLiquido {
  id: string
  residente_id: string
  tipo: TipoLiquido
  via: string
  volume_ml?: number | null
  medida?: string | null
  sem_medida: boolean
  ocorrido_em: string
  registrado_em: string
  autor_id: string
  autor_nome?: string | null
  observacao?: string | null
  estornado_em?: string | null
  motivo_estorno?: string | null
  substitui_id?: string | null
}

export interface Fechamento {
  id: string
  residente_id: string
  periodo_inicio: string
  periodo_fim: string
  total_entrada_ml: number
  total_saida_ml: number
  saldo_ml: number
  registros: number
  saidas_sem_medida: number
  observacao?: string | null
  fechado_por: string
  fechado_por_nome?: string | null
  fechado_em: string
  estornado_em?: string | null
  motivo_estorno?: string | null
}

export interface Totais { entrada_ml: number; saida_ml: number; saldo_ml: number; registros: number; saidas_sem_medida: number }
export interface Subtotal { chave: string; entrada_ml: number; saida_ml: number; registros: number }

export interface Consolidado {
  residente_id: string
  dia: string
  hora_inicio: number
  periodo_inicio: string
  periodo_fim: string
  aberto: boolean
  pode_fechar: boolean
  totais: Totais
  por_turno: Subtotal[]
  por_via: Subtotal[]
  fechamento?: Fechamento | null
  registros: RegistroLiquido[]
  medidas: MedidaRapida[]
}

export interface NovoRegistro {
  residente_id: string
  tipo: TipoLiquido
  via: string
  volume_ml?: number
  medida?: string
  sem_medida?: boolean
  ocorrido_em: string
  observacao?: string
}

export async function getBalanco(residenteId: string, dia?: string): Promise<Consolidado> {
  const { data } = await api.get<Consolidado>(`/balanco-hidrico/residentes/${residenteId}`, { params: dia ? { dia } : {} })
  return data
}

export async function registrarLiquido(registro: NovoRegistro): Promise<RegistroLiquido> {
  const { data } = await api.post<RegistroLiquido>('/balanco-hidrico/registros', registro)
  return data
}

export async function corrigirLiquido(id: string, motivo: string, substituto?: NovoRegistro) {
  const { data } = await api.post(`/balanco-hidrico/registros/${id}/estornar`, {
    motivo: motivo.trim(), ...(substituto ? { substituto } : {}),
  })
  return data
}

export async function fecharBalanco(residenteId: string, dia: string, observacao?: string): Promise<Fechamento> {
  const { data } = await api.post<Fechamento>('/balanco-hidrico/fechamentos', {
    residente_id: residenteId, dia, ...(observacao?.trim() ? { observacao: observacao.trim() } : {}),
  })
  return data
}

export async function reabrirBalanco(fechamentoId: string, motivo: string): Promise<Fechamento> {
  const { data } = await api.post<Fechamento>(`/balanco-hidrico/fechamentos/${fechamentoId}/estornar`, { motivo: motivo.trim() })
  return data
}

export async function listarFechamentos(residenteId: string): Promise<Fechamento[]> {
  const { data } = await api.get<Fechamento[]>(`/balanco-hidrico/residentes/${residenteId}/fechamentos`)
  return data
}

/** "+200 mL" / "−150 mL" / "0 mL": sinal explícito, sem cor de normal/anormal (D12). */
export function formatarSaldo(ml: number): string {
  if (ml > 0) return `+${ml.toLocaleString('pt-BR')} mL`
  if (ml < 0) return `−${Math.abs(ml).toLocaleString('pt-BR')} mL`
  return '0 mL'
}

export function formatarMl(ml: number): string {
  return `${ml.toLocaleString('pt-BR')} mL`
}

/** Dia anterior/seguinte de um "AAAA-MM-DD", sem fuso no meio. */
export function deslocarDia(dia: string, dias: number): string {
  const d = new Date(`${dia}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + dias)
  return d.toISOString().slice(0, 10)
}
