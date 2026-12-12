import { api } from './api'
import { deCampoDataHora } from '../lib/tempo'

// Espelha SinalVitalCreate/SinalVitalResponse (backend/src/application/schemas.py:795-829)
// e o roteador de backend/src/main.py:1102-1194.
//
// Contrato do módulo: sinal vital não é editado nem apagado. Correção é o
// estorno (#339): o registro errado fica no histórico marcado como estornado.
// Tenant e autoria (`profissional`) vêm da sessão — o payload nunca os envia.

export type CampoSinal =
  | 'temperatura'
  | 'pressao_sistolica'
  | 'pressao_diastolica'
  | 'frequencia_cardiaca'
  | 'frequencia_respiratoria'
  | 'saturacao'
  | 'glicemia'
  | 'peso'

export interface SinalVitalPayload extends Partial<Record<CampoSinal, number>> {
  residente_id: string
  /** Instante ISO com fuso. Omitido = backend usa `datetime.now(timezone.utc)`. */
  data?: string
  observacao?: string
}

export interface SinalVital extends Partial<Record<CampoSinal, number | null>> {
  id: string
  residente_id: string
  profissional?: string | null
  data?: string | null
  observacao?: string | null
  estornado_em?: string | null
  estornado_por_nome?: string | null
  motivo_estorno?: string | null
  substitui_id?: string | null
  /** E1.6 (#373): valores na faixa de alerta da ILPI, calculado pelo backend na leitura. */
  fora_da_faixa?: ForaDaFaixa[]
}

export interface ForaDaFaixa {
  campo: CampoSinal
  /** Ex.: "Temperatura 38,5 °C (acima de 37,8)". */
  texto: string
}

export interface DefinicaoSinal {
  campo: CampoSinal
  label: string
  /** Unidade implícita do backend (schemas.py:792-794), explicitada aqui só para a tela. */
  unidade: string
  /** O backend declara `Optional[int]`; float com parte fracionária vira 422 no Pydantic. */
  inteiro: boolean
  /** Presentes apenas onde o schema declara `Field(ge=...)`/`Field(le=...)`. */
  min?: number
  max?: number
}

// A ordem é a clínica usual de aferição, não a do schema.
// `temperatura` NÃO tem `min`: o schema a declara como `Optional[float]` sem
// `ge`, e inventar um piso aqui criaria regra que o backend não tem.
export const SINAIS_VITAIS_CAMPOS: readonly DefinicaoSinal[] = [
  { campo: 'temperatura', label: 'Temperatura', unidade: '°C', inteiro: false },
  { campo: 'pressao_sistolica', label: 'Pressão sistólica', unidade: 'mmHg', inteiro: true, min: 0 },
  { campo: 'pressao_diastolica', label: 'Pressão diastólica', unidade: 'mmHg', inteiro: true, min: 0 },
  { campo: 'frequencia_cardiaca', label: 'Frequência cardíaca', unidade: 'bpm', inteiro: true, min: 0 },
  { campo: 'frequencia_respiratoria', label: 'Frequência respiratória', unidade: 'irpm', inteiro: true, min: 0 },
  { campo: 'saturacao', label: 'Saturação', unidade: '%', inteiro: true, min: 0, max: 100 },
  { campo: 'glicemia', label: 'Glicemia', unidade: 'mg/dL', inteiro: false, min: 0 },
  { campo: 'peso', label: 'Peso', unidade: 'kg', inteiro: false, min: 0 },
]

// Mesmo default de `list_sinais_vitais` (main.py:1125). Declarado aqui para que a
// tela avise quando a página pode ter sido truncada, em vez de omitir em silêncio.
export const SINAIS_VITAIS_LIMIT_PADRAO = 100

export interface SinaisVitaisConsultaParams {
  residente_id?: string
  /** #339: só aferições não estornadas (última aferição, gráficos, painéis). */
  vigentes?: boolean
  skip?: number
  limit?: number
}

export async function getSinaisVitais(params: SinaisVitaisConsultaParams = {}): Promise<SinalVital[]> {
  const { data } = await api.get<SinalVital[]>('/sinais-vitais/', { params })
  return data
}

/**
 * Conteúdo da aferição sem residente nem hora (#339: `substituto` do estorno,
 * `SinalVitalDados` no backend). Sem hora, vale a do original (mesmo fato).
 */
export type SinalVitalDados = Omit<SinalVitalPayload, 'residente_id' | 'data'>

export async function estornarSinalVital(
  id: string,
  motivo: string,
  substituto?: SinalVitalDados,
): Promise<{ estornado: SinalVital; substituto: SinalVital | null }> {
  // Substituto vai no MESMO pedido: depois do estorno não há como anexá-lo (409).
  const { data } = await api.post<{ estornado: SinalVital; substituto: SinalVital | null }>(
    `/sinais-vitais/${id}/estornar`, substituto ? { motivo, substituto } : { motivo })
  return data
}

export async function registrarSinalVital(payload: SinalVitalPayload): Promise<SinalVital> {
  const { data } = await api.post<SinalVital>('/sinais-vitais/', payload)
  return data
}

// ---- Formulário: estado, parsing e validação espelhada ----

export interface FormularioSinais {
  valores: Record<CampoSinal, string>
  /** Valor cru do input `datetime-local` (hora local do dispositivo). */
  data: string
  observacao: string
}

export const FORMULARIO_SINAIS_VAZIO: FormularioSinais = {
  valores: {
    temperatura: '',
    pressao_sistolica: '',
    pressao_diastolica: '',
    frequencia_cardiaca: '',
    frequencia_respiratoria: '',
    saturacao: '',
    glicemia: '',
    peso: '',
  },
  data: '',
  observacao: '',
}

// Vírgula decimal é o que a equipe digita ("36,8"). `<input type="number">`
// descarta a vírgula em boa parte dos navegadores, e o campo pareceria estar
// "comendo" a tecla — por isso os campos são texto e a conversão acontece aqui.
// A regex recusa o que `Number` aceitaria por engano (string vazia vira 0,
// espaços viram 0, "1e3" vira 1000).
const NUMERO_ACEITO = /^-?\d+(?:[.,]\d+)?$/

export function parseNumero(bruto: string): number | null {
  const texto = bruto.trim()
  if (!texto) return null
  if (!NUMERO_ACEITO.test(texto)) return Number.NaN
  return Number(texto.replace(',', '.'))
}

/** Converte o valor local do input para instante ISO com fuso. */
export function dataLocalParaISO(valor: string): string | null {
  const texto = valor.trim()
  if (!texto) return null
  // E1.1 (#371): o que o plantonista digitou é hora local da ILPI, não do aparelho.
  const instante = deCampoDataHora(texto)
  if (!instante) return null
  return instante.toISOString()
}

export interface ResultadoPayload {
  erro: string | null
  payload: SinalVitalPayload | null
}

/** Formulário do substituto preenchido com a aferição que será estornada (vírgula decimal, como a equipe digita). */
export function formularioDeSinal(registro: SinalVital): FormularioSinais {
  const valores = { ...FORMULARIO_SINAIS_VAZIO.valores }
  for (const def of SINAIS_VITAIS_CAMPOS) {
    const v = registro[def.campo]
    if (typeof v === 'number') valores[def.campo] = String(v).replace('.', ',')
  }
  return { valores, data: '', observacao: registro.observacao ?? '' }
}

/** Valida os sinais e a observação (sem residente nem hora). */
export function montarDadosSinais(form: FormularioSinais): { erro: string | null; dados: SinalVitalDados | null } {
  const numeros: Partial<Record<CampoSinal, number>> = {}
  for (const def of SINAIS_VITAIS_CAMPOS) {
    const bruto = form.valores[def.campo] ?? ''
    if (!bruto.trim()) continue

    const valor = parseNumero(bruto)
    if (valor === null || Number.isNaN(valor)) {
      return { erro: `${def.label} deve ser um número válido.`, dados: null }
    }
    if (def.inteiro && !Number.isInteger(valor)) {
      return { erro: `${def.label} aceita apenas número inteiro.`, dados: null }
    }
    const abaixo = def.min !== undefined && valor < def.min
    const acima = def.max !== undefined && valor > def.max
    if (abaixo || acima) {
      // Campo com faixa fechada (saturação) fala em faixa; os demais só têm piso.
      const mensagem = def.max !== undefined
        ? `${def.label} deve estar entre ${def.min ?? 0} e ${def.max} ${def.unidade}.`
        : `${def.label} não pode ser menor que ${def.min} ${def.unidade}.`
      return { erro: mensagem, dados: null }
    }
    numeros[def.campo] = valor
  }

  // Espelha o validador `pelo_menos_um_sinal` (schemas.py:808-822).
  if (Object.keys(numeros).length === 0) {
    return { erro: 'Informe pelo menos um sinal vital.', dados: null }
  }
  const dados: SinalVitalDados = { ...numeros }
  if (form.observacao.trim()) dados.observacao = form.observacao.trim()
  return { erro: null, dados }
}

export function montarPayload(residenteId: string, form: FormularioSinais): ResultadoPayload {
  if (!residenteId) return { erro: 'Selecione o residente.', payload: null }
  const { erro, dados } = montarDadosSinais(form)
  if (erro || !dados) return { erro, payload: null }

  const payload: SinalVitalPayload = { residente_id: residenteId, ...dados }

  // `data` só viaja quando preenchida: ausente, o backend carimba o instante atual.
  if (form.data.trim()) {
    const iso = dataLocalParaISO(form.data)
    if (!iso) return { erro: 'Data e hora inválidas.', payload: null }
    payload.data = iso
  }

  return { erro: null, payload }
}

/**
 * Aviso na digitação. Por padrão o backend aceita; se a ILPI configurou
 * "bloquear" (E1.6, #373), o backend recusa com mensagem própria.
 */
export function avisoPressao(form: FormularioSinais): string | null {
  const sistolica = parseNumero(form.valores.pressao_sistolica)
  const diastolica = parseNumero(form.valores.pressao_diastolica)
  if (sistolica === null || diastolica === null) return null
  if (Number.isNaN(sistolica) || Number.isNaN(diastolica)) return null
  if (sistolica > diastolica) return null
  return 'Sistólica menor ou igual à diastólica. Confira a ordem dos valores.'
}

export interface SinalMedido {
  label: string
  texto: string
  /** E1.6 (#373): fora da faixa de alerta da ILPI (destacar no cartão). */
  alterado: boolean
}

/** Só os sinais realmente medidos, já com unidade, para exibição em lista. */
export function sinaisMedidos(registro: SinalVital): SinalMedido[] {
  const alterados = new Set((registro.fora_da_faixa ?? []).map(f => f.campo))
  const medidos: SinalMedido[] = []
  for (const def of SINAIS_VITAIS_CAMPOS) {
    const valor = registro[def.campo]
    if (valor === null || valor === undefined) continue
    medidos.push({ label: def.label, texto: `${String(valor).replace('.', ',')} ${def.unidade}`, alterado: alterados.has(def.campo) })
  }
  return medidos
}

/** Texto curto para quem lê só o resumo: "Temperatura 38,5 °C (acima de 37,8)". */
export function resumoForaDaFaixa(registro: SinalVital): string | null {
  const itens = registro.fora_da_faixa ?? []
  return itens.length ? itens.map(f => f.texto).join(' · ') : null
}
