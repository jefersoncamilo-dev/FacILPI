import { api } from './api'
import { limitesDoDiaLocal } from '../lib/tempo'
import type { Detalhes } from '../lib/cuidadoDetalhes'

// Espelha PlantaoItem de backend/src/application/schemas.py e a projeção de
// backend/src/application/rotina.py. `/plantao/` é READ-ONLY: nenhuma linha é
// criada ali. Toda escrita vai para o endpoint oficial do fato subjacente.
export type PlantaoOrigem = 'cuidado' | 'medicacao' | 'intercorrencia'

export interface PlantaoItem {
  origem: PlantaoOrigem
  registro_id: string
  residente_id: string
  descricao: string
  // Intercorrência aberta não tem horário previsto; a projeção envia null e
  // ordena esses itens por último.
  previsto_em?: string | null
  // Só `cuidado` carrega prioridade (vem da ProgramacaoCuidado).
  prioridade?: string | null
  // #417: refeição da intervenção (DESJEJUM, ALMOCO…); com ela o registro pergunta "Quanto comeu".
  refeicao?: string | null
  // S6.2 (#466): tipo de cuidado da intervenção; com ele o registro mostra os campos rápidos.
  tipo_cuidado?: string | null
  // G3: "Ala B · Quarto 12 · Leito A" do leito atual; null sem leito.
  local?: string | null
  // UX-01E: grau de dependência ATIVO ('Grau I' | 'Grau II' | 'Grau III'); null sem grau.
  grau?: string | null
  // E1.3 (#372): só em dose — o que foi prescrito, para o diálogo dizer sobre qual remédio é.
  medicacao?: { medicamento?: string | null; dose?: string | null; unidade?: string | null; via?: string | null } | null
}

export interface PlantaoConsultaParams {
  a_partir_de?: string
  ate?: string
  residente_id?: string
  limit?: number
}

// Mesmo default do backend (rotina.py). Declarado aqui para que a tela saiba
// quando a projeção pode ter sido truncada e avise, em vez de omitir em silêncio.
export const PLANTAO_LIMIT_PADRAO = 200

// UX-01A.2: a fila começa 24 h atrás (a janela do alerta "sem registro"), senão
// nada atrasado aparece. Revalidação 16/12: a aba Hoje usa a mesma janela.
export const JANELA_ATRASO_PLANTAO_MS = 24 * 60 * 60 * 1000

/**
 * Texto do item na tela (UX-11 / #101). A projeção devolve descrições técnicas
 * sem acento ("Dose prevista de medicacao", "Intercorrencia aberta: Queda");
 * o contrato não muda — só o que aparece para a equipe.
 */
export function rotuloDoItem(item: Pick<PlantaoItem, 'origem' | 'descricao'> & Pick<Partial<PlantaoItem>, 'medicacao'>): string {
  // Revalidação 16/12 (E5.8): a dose diz qual é o remédio, como na aba Medicação.
  if (item.origem === 'medicacao') {
    if (item.medicacao?.medicamento) return rotuloDaDose(item.medicacao)
    return !item.descricao || /^Dose prevista de medica/i.test(item.descricao) ? 'Dose prevista de medicação' : item.descricao
  }
  if (item.origem === 'intercorrencia') {
    const tipo = (item.descricao || '').replace(/^Intercorr[eê]ncia aberta:\s*/i, '').trim()
    return tipo ? `Intercorrência aberta: ${tipo}` : 'Intercorrência aberta'
  }
  return item.descricao || 'Cuidado programado'
}

/** "Losartana 50 mg 1 cp" — o mesmo nome da dose em todas as telas. */
export function rotuloDaDose(medicacao?: PlantaoItem['medicacao']): string {
  if (!medicacao?.medicamento) return 'Dose prevista de medicação'
  const dose = [medicacao.dose, medicacao.unidade].filter(Boolean).join(' ')
  return dose ? `${medicacao.medicamento} ${dose}` : medicacao.medicamento
}

/** Mensagem depois de registrar uma dose: a recusa não é "administração registrada". */
export function mensagemDoRegistroDeDose(resultado: ResultadoDose): string {
  if (resultado === 'recusada') return 'Recusa registrada.'
  if (resultado === 'omitida') return 'Registrado: dose não administrada.'
  return 'Dose registrada como dada.'
}

export const PLANTAO_ORIGENS: { value: PlantaoOrigem; label: string }[] = [
  { value: 'cuidado', label: 'Cuidados' },
  { value: 'medicacao', label: 'Medicação' },
  { value: 'intercorrencia', label: 'Intercorrências' },
]

export async function getPlantao(params: PlantaoConsultaParams = {}): Promise<PlantaoItem[]> {
  const { data } = await api.get<PlantaoItem[]>('/plantao/', { params })
  return data
}

// ---- Escrita: cada origem tem seu endpoint oficial ----

// ExecucaoCreate: justificativa é obrigatória quando o resultado não é "executada".
export type ResultadoCuidado = 'executada' | 'recusada' | 'omitida'

export interface ExecucaoCuidadoPayload {
  ocorrencia_id: string
  resultado: ResultadoCuidado
  ocorrido_em: string
  observacao?: string
  justificativa?: string
  percentual_consumido?: PercentualConsumido
  justificativa_divergencia?: string
  /** S6.2 (#466): campos rápidos, só com "executada"; o servidor valida pelo tipo da intervenção. */
  detalhes?: Detalhes
}

// G4 (D6): quanto da refeição foi consumido; opcional e só com "executada".
export type PercentualConsumido = 0 | 25 | 50 | 75 | 100
export const PERCENTUAIS_CONSUMO: PercentualConsumido[] = [0, 25, 50, 75, 100]

/** #417: "quanto comeu" só em cuidado de refeição, pela refeição marcada na intervenção (não pelo nome). */
export function ehRefeicao(item: { refeicao?: string | null }): boolean {
  return Boolean(item.refeicao)
}

export async function registrarExecucaoCuidado(payload: ExecucaoCuidadoPayload) {
  const { data } = await api.post('/execucoes-cuidado/', payload)
  return data
}

// UX-01A: rótulos operacionais; o enum do backend não muda.
export const ROTULO_RESULTADO_CUIDADO: Record<ResultadoCuidado, string> = {
  executada: 'Realizado',
  recusada: 'Recusado',
  omitida: 'Não realizado',
}

export interface RegistroCuidado {
  resultado: ResultadoCuidado
  justificativa?: string
  observacao?: string
  // G7: horário real do cuidado (ISO), até 24 h para trás; ausente = agora.
  ocorrido_em?: string
  percentual_consumido?: PercentualConsumido | null
  /** S6.2 (#466): campos rápidos do tipo de cuidado (já sem o `tipo`). */
  detalhes?: Detalhes
  /** E1.4 (#372): justificativa quando a API aponta registro fora da janela. */
  justificativa_divergencia?: string
}

/**
 * Registro de UM cuidado do plantão, no instante atual (ou no informado). Ponto único de escrita
 * da tela: o registro em lote (UX-01C) chama esta função item a item — o banco
 * continua recebendo uma execução por ocorrência.
 */
export async function registrarCuidado(item: Pick<PlantaoItem, 'registro_id'>, registro: RegistroCuidado) {
  const justificativa = registro.justificativa?.trim()
  const observacao = registro.observacao?.trim()
  return registrarExecucaoCuidado({
    ocorrencia_id: item.registro_id,
    resultado: registro.resultado,
    ocorrido_em: registro.ocorrido_em ?? new Date().toISOString(),
    ...(registro.resultado !== 'executada' && justificativa ? { justificativa } : {}),
    ...(observacao ? { observacao } : {}),
    ...(registro.resultado === 'executada' && registro.percentual_consumido != null
      ? { percentual_consumido: registro.percentual_consumido } : {}),
    ...(registro.resultado === 'executada' && registro.detalhes ? { detalhes: registro.detalhes } : {}),
    ...(registro.justificativa_divergencia?.trim() ? { justificativa_divergencia: registro.justificativa_divergencia.trim() } : {}),
  })
}

// ---- UX-01F: correção de registros de cuidado (decisão A) ----
// Correção = estorno (`execucoes:corrigir`): o registro original nunca é apagado,
// fica marcado como corrigido com motivo, autor e horário. Só cuidados.

export interface ExecucaoRegistrada {
  id: string
  residente_id: string
  ocorrencia_id: string
  resultado: ResultadoCuidado
  ocorrido_em: string
  observacao?: string | null
  justificativa?: string | null
  estornado_em?: string | null
  motivo_estorno?: string | null
  substitui_id?: string | null
  descricao?: string | null
  // #417: refeição da intervenção; a correção pergunta "Quanto comeu" com ela.
  refeicao?: string | null
  executor_nome?: string | null
  percentual_consumido?: PercentualConsumido | null
  // S6.2 (#466): tipo da intervenção e detalhes gravados (com `tipo`, posto pelo servidor).
  tipo_cuidado?: string | null
  detalhes?: Record<string, unknown> | null
}

export async function listarRegistrosRecentes(aPartirDe: string): Promise<ExecucaoRegistrada[]> {
  const { data } = await api.get<ExecucaoRegistrada[]>('/execucoes-cuidado/', { params: { a_partir_de: aPartirDe, limit: 200 } })
  return data
}

export interface Correcao {
  motivo: string
  // null = anular: o registro não deveria existir e o cuidado volta para a fila.
  novo: RegistroCuidado | null
}

export async function corrigirRegistro(registro: ExecucaoRegistrada, correcao: Correcao) {
  const justificativa = correcao.novo?.justificativa?.trim()
  const observacao = correcao.novo?.observacao?.trim()
  const { data } = await api.post(`/execucoes-cuidado/${registro.id}/estornar`, {
    motivo: correcao.motivo.trim(),
    ...(correcao.novo
      ? {
          substituto: {
            ocorrencia_id: registro.ocorrencia_id,
            resultado: correcao.novo.resultado,
            // Corrige o resultado, não o horário: o fato continua no mesmo instante.
            ocorrido_em: registro.ocorrido_em,
            ...(correcao.novo.resultado !== 'executada' && justificativa ? { justificativa } : {}),
            // E3.7 (D53): a correção também corrige quanto comeu.
            ...(correcao.novo.resultado === 'executada' && correcao.novo.percentual_consumido != null
              ? { percentual_consumido: correcao.novo.percentual_consumido } : {}),
            ...(correcao.novo.resultado === 'executada' && correcao.novo.detalhes ? { detalhes: correcao.novo.detalhes } : {}),
            ...(observacao ? { observacao } : {}),
          },
        }
      : {}),
  })
  return data
}

// C5AdministracaoCreate: quantidade obrigatória quando "administrada";
// justificativa obrigatória nos demais resultados.
export type ResultadoDose = 'administrada' | 'recusada' | 'omitida'

export interface AdministracaoPayload {
  dose_prevista_id: string
  resultado: ResultadoDose
  ocorrido_em: string
  quantidade_realizada?: number
  justificativa?: string
  observacao?: string
  /** E1.3 (#372): justificativa quando a API aponta divergência (quantidade, fora da janela). */
  justificativa_divergencia?: string
}

/** #435: registro "se necessário" (SOS); a dose nasce junto, com o motivo. */
export interface AdministracaoSobDemandaPayload {
  prescricao_id: string
  resultado: Extract<ResultadoDose, 'administrada' | 'recusada'>
  ocorrido_em: string
  motivo: string
  quantidade_realizada?: number
  justificativa?: string
  observacao?: string
  justificativa_divergencia?: string
}

export async function registrarAdministracaoSobDemanda(payload: AdministracaoSobDemandaPayload) {
  const { data } = await api.post('/administracoes/sob-demanda', payload)
  return data
}

export interface Divergencia { chave: string; texto: string }

/** E1.3/E1.4 (#372): 409 REGISTRO_DIVERGENTE traz o que diverge; o registro só entra com justificativa. */
export function divergenciasPendentes(e: unknown): Divergencia[] | undefined {
  const resposta = (e as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  const detail = resposta?.data?.detail as { code?: unknown; divergencias?: unknown } | undefined
  if (resposta?.status !== 409 || detail?.code !== 'REGISTRO_DIVERGENTE' || !Array.isArray(detail.divergencias)) return undefined
  return detail.divergencias as Divergencia[]
}

/** Dose prescrita como número para pré-preencher a quantidade ("1", "0,5"); '' se não for numérica. */
export function quantidadePrescrita(dose?: string | null): string {
  const n = Number(String(dose ?? '').trim().replace(',', '.'))
  return Number.isFinite(n) && n > 0 ? String(n) : ''
}

export async function registrarAdministracao(payload: AdministracaoPayload) {
  const { data } = await api.post('/administracoes/', payload)
  return data
}

// ---- #11 (D2 = sim): estorno de administração de dose ----
// Mesmo modelo da UX-01F, com `administracoes:corrigir` (Enfermagem e RT):
// motivo obrigatório, substituto opcional, nada apagado.

export const ROTULO_RESULTADO_DOSE: Record<ResultadoDose, string> = {
  administrada: 'Administrada',
  recusada: 'Recusada',
  omitida: 'Não administrada',
}

export interface AdministracaoRegistrada {
  id: string
  residente_id: string
  dose_prevista_id: string
  resultado: ResultadoDose
  ocorrido_em: string
  quantidade_realizada?: string | number | null
  justificativa?: string | null
  estornado_em?: string | null
  motivo_estorno?: string | null
  substitui_id?: string | null
  descricao?: string | null
  executor_nome?: string | null
  /** R5 (#489): quem anulou ou corrigiu. */
  estornado_por_nome?: string | null
  /** E1.5 (#372): horário previsto, dose prescrita e se o estorno anulou a dose (sem substituto). */
  previsto_em?: string | null
  dose_prescrita?: string | null
  unidade?: string | null
  anulada?: boolean | null
  /** #435: "sob_demanda" = dose do SOS; o motivo vem junto. */
  origem?: string | null
  motivo_sob_demanda?: string | null
}

export async function listarDosesRecentes(aPartirDe: string): Promise<AdministracaoRegistrada[]> {
  const { data } = await api.get<AdministracaoRegistrada[]>('/administracoes/', { params: { a_partir_de: aPartirDe, limit: 200 } })
  return data
}

/** Pós-QA E5.8: registros de dose do residente desde o começo do dia (local). */
export async function listarDosesDoResidente(residenteId: string, dia = new Date()): Promise<AdministracaoRegistrada[]> {
  // Desde o começo do dia local da ILPI; registro antecipado de ontem para dose de hoje
  // ainda é casado pelo dose_prevista_id, então a janela começa 24 h antes.
  const desde = new Date(limitesDoDiaLocal(dia).inicio.getTime() - 24 * 60 * 60 * 1000)
  const { data } = await api.get<AdministracaoRegistrada[]>('/administracoes/', {
    params: { residente_id: residenteId, a_partir_de: desde.toISOString(), limit: 500 },
  })
  return data
}

export interface CorrecaoDose {
  motivo: string
  // null = anular: a dose volta a ficar pendente.
  novo: { resultado: ResultadoDose; justificativa?: string; quantidade_realizada?: number } | null
}

export async function corrigirDose(registro: AdministracaoRegistrada, correcao: CorrecaoDose) {
  const justificativa = correcao.novo?.justificativa?.trim()
  const { data } = await api.post(`/administracoes/${registro.id}/estornar`, {
    motivo: correcao.motivo.trim(),
    ...(correcao.novo
      ? {
          substituto: {
            resultado: correcao.novo.resultado,
            // Corrige o resultado, não o horário: o fato continua no mesmo instante.
            ocorrido_em: registro.ocorrido_em,
            ...(correcao.novo.resultado === 'administrada'
              ? { quantidade_realizada: correcao.novo.quantidade_realizada }
              : justificativa ? { justificativa } : {}),
          },
        }
      : {}),
  })
  return data
}

// IntercorrenciaEncerrar: desfecho não pode ser vazio.
export async function encerrarIntercorrencia(intercorrenciaId: string, desfecho: string) {
  const { data } = await api.post(`/intercorrencias/${intercorrenciaId}/encerrar`, { desfecho })
  return data
}

// Nome do residente não vem na projeção, só o id. A busca é auxiliar: se falhar,
// a tela mostra o id — degradar o rótulo é aceitável, esconder pendência não é.
export interface ResidenteResumo {
  id: string
  nome: string
  // Texto livre do cadastro; o avatar só usa se for imagem (data:image ou https).
  foto?: string | null
  // #344 (D6): anotação antiga de alergia, texto livre e só leitura (#349).
  alergias?: string | null
}

export async function getResidentesResumo(): Promise<ResidenteResumo[]> {
  const { data } = await api.get<ResidenteResumo[]>('/residentes/')
  return data
}

// ---- UX-NAV-5 (#302): mapa da rotina do turno (somente leitura) ----

export type Turno = 'manha' | 'tarde' | 'noite'
export type SituacaoMapa = 'concluido' | 'ressalva' | 'pendente' | 'atrasado' | 'nao_se_aplica'

export interface MapaItem {
  origem: 'cuidado' | 'medicacao'
  registro_id: string
  residente_id: string
  descricao: string
  previsto_em: string
  situacao: SituacaoMapa
}

export interface MapaRotina {
  dia: string
  turno: Turno
  inicio: string
  fim: string
  fuso: string
  agora: string
  ve_medicacao: boolean
  residentes: { id: string; nome: string; ala: string | null; local: string | null }[]
  itens: MapaItem[]
}

export async function getMapaRotina(params: { dia?: string; turno: Turno }): Promise<MapaRotina> {
  const { data } = await api.get<MapaRotina>('/plantao/mapa', { params })
  return data
}
