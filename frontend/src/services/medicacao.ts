import { api } from './api'
import { fusoIlpi, limitesDoDiaLocal } from '../lib/tempo'

// Espelha os schemas C5 de backend/src/application/schemas.py e as rotas de
// backend/src/application/medicacao.py. Sem estoque ou lote (DOMAIN_RULES,
// seção Medicação). Tenant e autoria vêm da sessão; nada disso é enviado daqui.
// #434/#436: posologia por horários fixos, "a cada X horas" ou "se necessário" (SOS).

export type SituacaoPrescricao = 'rascunho' | 'ativa' | 'suspensa' | 'encerrada' | 'substituida'

export type TipoPosologia = 'horarios_fixos' | 'intervalo' | 'se_necessario'

/** D9: só divisores de 24, para o dia fechar sempre nos mesmos horários. */
export const INTERVALOS_HORAS = [1, 2, 3, 4, 6, 8, 12, 24] as const

export const ROTULO_TIPO_POSOLOGIA: Record<TipoPosologia, string> = {
  horarios_fixos: 'Horários fixos',
  intervalo: 'A cada X horas',
  se_necessario: 'Se necessário',
}

/** Campos de posologia da prescrição (C5PrescricaoCreate/Response, 062). */
export interface Posologia {
  tipo_posologia?: TipoPosologia | string | null
  intervalo_horas?: number | null
  sos_indicacao?: string | null
  sos_intervalo_minimo_min?: number | null
  sos_max_doses_24h?: number | null
}

export interface Medicamento {
  id: string
  nome: string
  principio_ativo?: string | null
  concentracao?: string | null
  apresentacao?: string | null
  situacao: 'ativo' | 'inativo'
}

export interface Programacao {
  id: string
  horarios: string[]
  timezone: string
  vigencia_inicio: string
  vigencia_fim?: string | null
  situacao: string
}

export interface Prescricao extends Posologia {
  id: string
  residente_id: string
  medicamento_id: string
  prescritor: string
  prescritor_nome?: string | null
  prescritor_categoria?: string | null
  prescritor_conselho?: string | null
  prescritor_numero?: string | null
  prescritor_uf?: string | null
  dose: string
  unidade?: string | null
  via?: string | null
  frequencia?: string | null
  inicio: string
  termino?: string | null
  orientacoes?: string | null
  medicamento_snapshot?: { nome?: string } | null
  situacao: SituacaoPrescricao | string
  anterior_id?: string | null
  motivo_suspensao?: string | null
  motivo_encerramento?: string | null
  motivo_versao?: string | null
  programacao?: Programacao | null
  /** #345: só na criação do rascunho; avisa cedo. */
  alertas?: AlertaPrescricao[]
  /** #387 (E2.7): motivo da substituição (vem da versão seguinte) e alertas confirmados. */
  motivo_substituicao?: string | null
  alertas_confirmados?: { texto: string; justificativa?: string | null; confirmado_em?: string | null; confirmado_por_nome?: string | null }[]
  /** #435: só no SOS; calculado na leitura sobre os registros vigentes. Informa, não bloqueia. */
  sos_resumo?: SosResumo | null
}

export interface SosResumo {
  ultimo_registro_em?: string | null
  ultimo_resultado?: string | null
  ultima_administrada_em?: string | null
  /** Última dada + intervalo mínimo; null sem dose dada. */
  pode_a_partir_de?: string | null
  administradas_24h: number
}

export interface DosePrevista {
  id: string
  residente_id: string
  prescricao_id: string
  previsto_em: string
  situacao: string
  pendente: boolean
  /** #435: "sob_demanda" = dose do SOS, nascida com o registro (nunca pendente). */
  origem?: 'programada' | 'sob_demanda' | string
  motivo_sob_demanda?: string | null
  /** #439: prevista durante a internação: pausada, não atrasada. */
  pausada_internacao?: boolean
}

// E2.1 (#381): sem prescritor no corpo. O backend grava quem prescreve, com o
// nome e o conselho do cadastro dele.
export interface PrescricaoNova extends Posologia {
  residente_id: string
  medicamento_id: string
  dose: string
  unidade: string
  via: string
  frequencia?: string
  inicio: string
  orientacoes?: string
}

export interface Ativacao {
  /** Horários fixos; vazio no intervalo e no SOS. */
  horarios?: string[]
  /** "A cada X horas": o servidor gera os horários do dia a partir deste. */
  primeiro_horario?: string
  timezone: string
  vigencia_inicio: string
  /** #345: chaves dos alertas confirmados (todos os que exigem confirmação) + uma justificativa. */
  confirmacoes?: string[]
  justificativa_alerta?: string
}

/**
 * #345: aviso de alergia ou duplicidade na prescrição. O sistema avisa; a
 * pessoa decide. Só os que têm `requer_confirmacao` impedem a ativação sem
 * confirmação com justificativa.
 */
export interface AlertaPrescricao {
  tipo: 'alergia' | 'duplicidade' | 'alergia_texto_livre'
  chave: string
  referencia_id?: string | null
  texto: string
  requer_confirmacao: boolean
}

/** Limitação declarada da conferência (D2). */
export const LIMITE_CONFERENCIA =
  'A conferência de alergia e duplicidade é feita pelo nome e pelo princípio ativo do medicamento; não cobre classe nem reatividade cruzada.'

/** Alertas do 409 `MEDICACAO_ALERTA_PENDENTE`; undefined para qualquer outro erro. */
export function alertasPendentes(e: unknown): AlertaPrescricao[] | undefined {
  const resposta = (e as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  const detail = resposta?.data?.detail as { code?: unknown; alertas?: unknown } | undefined
  if (resposta?.status !== 409 || detail?.code !== 'MEDICACAO_ALERTA_PENDENTE' || !Array.isArray(detail.alertas)) return undefined
  return detail.alertas as AlertaPrescricao[]
}

export const SITUACOES: { value: SituacaoPrescricao; label: string }[] = [
  { value: 'ativa', label: 'Ativas' },
  { value: 'rascunho', label: 'Rascunhos' },
  { value: 'suspensa', label: 'Suspensas' },
  { value: 'encerrada', label: 'Encerradas' },
  { value: 'substituida', label: 'Substituídas' },
]

/** "08:00, 20:00" → ["08:00", "20:00"]; ordena e remove vazios. */
export function lerHorarios(texto: string): string[] {
  return texto.split(/[\s,;]+/).map(h => h.trim()).filter(Boolean).sort()
}

/** Prévia do "a cada X horas" (mesma conta do servidor): primeiro horário + k·X, ordenados no dia. */
export function horariosDoIntervalo(primeiro: string, intervaloHoras: number): string[] {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(primeiro)
  if (!m || !INTERVALOS_HORAS.includes(intervaloHoras as (typeof INTERVALOS_HORAS)[number])) return []
  const inicio = Number(m[1]) * 60 + Number(m[2])
  return Array.from({ length: 24 / intervaloHoras }, (_, k) => (inicio + k * intervaloHoras * 60) % 1440)
    .sort((a, b) => a - b)
    .map(min => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`)
}

/** "360" min → "6 h"; "90" → "1 h 30 min". */
export function rotuloMinutos(minutos: number): string {
  const h = Math.floor(minutos / 60), m = minutos % 60
  return [h ? `${h} h` : '', m ? `${m} min` : ''].filter(Boolean).join(' ') || '0 min'
}

/**
 * Rótulo da posologia para listas, prontuário e anamnese (#436): "Se necessário · {indicação}",
 * "a cada X h" ou, em horário fixo, "N vezes ao dia: 08:00, 20:00". Sem tipo nem horários,
 * cai no texto livre da frequência (legado).
 */
export function rotuloPosologia(p: Posologia & { frequencia?: string | null; programacao?: { horarios?: string[] | null } | null },
                                { comHorarios = true } = {}): string | null {
  if (p.tipo_posologia === 'se_necessario') return `Se necessário${p.sos_indicacao ? ` · ${p.sos_indicacao}` : ''}`
  const horarios = p.programacao?.horarios ?? []
  if (p.tipo_posologia === 'intervalo' && p.intervalo_horas) {
    return `a cada ${p.intervalo_horas} h${comHorarios && horarios.length ? `: ${horarios.join(', ')}` : ''}`
  }
  if (horarios.length) {
    const vezes = `${horarios.length === 1 ? '1 vez' : `${horarios.length} vezes`} ao dia`
    return comHorarios ? `${vezes}: ${horarios.join(', ')}` : vezes
  }
  return p.frequencia || null
}

export function fusoLocal(): string {
  // E1.1 (#371): fuso da ILPI, nunca o do navegador. O backend ignora este campo e usa o da ILPI.
  return fusoIlpi()
}

export async function getMedicamentos(): Promise<Medicamento[]> {
  const { data } = await api.get<Medicamento[]>('/medicamentos/', { params: { limit: 500 } })
  return data
}

export interface MedicamentoNovo {
  nome: string
  concentracao?: string
  principio_ativo?: string
}

/** #462: campos vazios não vão (o backend recusa texto vazio); nome + concentração é a chave do E3.6. */
export async function criarMedicamento(novo: MedicamentoNovo): Promise<Medicamento> {
  const corpo: Record<string, string> = { nome: novo.nome.trim() }
  for (const campo of ['concentracao', 'principio_ativo'] as const) {
    const valor = novo[campo]?.trim()
    if (valor) corpo[campo] = valor
  }
  const { data } = await api.post<Medicamento>('/medicamentos/', corpo)
  return data
}

export async function getPrescricoes(residenteId: string): Promise<Prescricao[]> {
  const { data } = await api.get<Prescricao[]>('/prescricoes/', { params: { residente_id: residenteId, limit: 500 } })
  return data
}

/** #437: SOS ativo de todos os residentes da ILPI (seção "Se necessário" do Meu Plantão). */
export async function getSosAtivos(): Promise<Prescricao[]> {
  const { data } = await api.get<Prescricao[]>('/prescricoes/', {
    params: { situacao: 'ativa', tipo_posologia: 'se_necessario', limit: 500 },
  })
  return data
}

export async function criarPrescricao(payload: PrescricaoNova): Promise<Prescricao> {
  const { data } = await api.post<Prescricao>('/prescricoes/', payload)
  return data
}

export async function ativarPrescricao(id: string, payload: Ativacao): Promise<Prescricao> {
  const { data } = await api.post<Prescricao>(`/prescricoes/${id}/ativar`, payload)
  return data
}

export async function suspenderPrescricao(id: string, motivo: string): Promise<Prescricao> {
  const { data } = await api.post<Prescricao>(`/prescricoes/${id}/suspender`, { motivo })
  return data
}

export async function encerrarPrescricao(id: string, motivo: string): Promise<Prescricao> {
  const { data } = await api.post<Prescricao>(`/prescricoes/${id}/encerrar`, { motivo })
  return data
}

export async function substituirPrescricao(
  id: string, payload: { motivo: string; prescricao: PrescricaoNova; programacao: Ativacao },
): Promise<Prescricao> {
  const { data } = await api.post<Prescricao>(`/prescricoes/${id}/substituir`, payload)
  return data
}

export async function getDosesDoDia(residenteId: string, dia = new Date()): Promise<DosePrevista[]> {
  // Dia local da ILPI, não o do navegador.
  const { inicio, fim } = limitesDoDiaLocal(dia)
  const { data } = await api.get<DosePrevista[]>('/doses-previstas/', {
    params: { residente_id: residenteId, desde: inicio.toISOString(), ate: fim.toISOString(), limit: 500 },
  })
  return data
}
