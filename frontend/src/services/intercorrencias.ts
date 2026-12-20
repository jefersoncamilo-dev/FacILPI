import { api } from './api'
import { deCampoDataHora, paraCampoDataHora } from '../lib/tempo'

// Espelha IntercorrenciaCreate/IntercorrenciaResponse (backend/src/application/schemas.py:832-900)
// e o roteador de backend/src/main.py:1209-1340.
//
// Contrato do módulo: leitura, criação e estorno (#339). Não há edição: o PATCH
// responde 410. O encerramento é feito pelo Meu Plantão e não é duplicado aqui.
//
// Tenant (`ilpi_id`), autoria (`responsavel`), `situacao`, `desfecho` e o
// timestamp técnico `data` são resolvidos pelo backend. O cliente nunca os envia.

export type Gravidade = 'leve' | 'moderada' | 'grave'

export const GRAVIDADES: { value: Gravidade; label: string }[] = [
  { value: 'leve', label: 'Leve' },
  { value: 'moderada', label: 'Moderada' },
  { value: 'grave', label: 'Grave' },
]

/** #438 (067, D1): categoria enumerada do evento; o legado volta como "outra". */
export type Categoria = 'queda' | 'lesao_pressao' | 'infeccao' | 'broncoaspiracao' | 'evasao' | 'outra'

export const CATEGORIAS: { value: Categoria; label: string }[] = [
  { value: 'queda', label: 'Queda' },
  { value: 'lesao_pressao', label: 'Lesão por pressão' },
  { value: 'infeccao', label: 'Infecção' },
  { value: 'broncoaspiracao', label: 'Broncoaspiração' },
  { value: 'evasao', label: 'Evasão' },
  { value: 'outra', label: 'Outra' },
]

export const ehCategoria = (valor: unknown): valor is Categoria => CATEGORIAS.some(c => c.value === valor)

/** Rótulo da categoria; sem categoria (resposta antiga) é "Outra", como o default da 067. */
export function rotuloCategoria(categoria: string | null | undefined): string {
  if (!categoria) return 'Outra'
  return CATEGORIAS.find(c => c.value === categoria)?.label ?? categoria
}

/** #438 (decisão do PO): conta como queda a categoria "Queda" e, em "Outra"
 * (o legado anterior à 067 ficou assim), o mesmo critério de texto de antes da
 * #438. Outra categoria explícita não entra pelo texto: recategorizar vale. */
export function contaComoQueda(i: Pick<Intercorrencia, 'categoria' | 'tipo'>): boolean {
  if (i.categoria === 'queda') return true
  if (i.categoria && i.categoria !== 'outra') return false
  return /queda/i.test(i.tipo ?? '')
}

export interface IntercorrenciaPayload {
  residente_id: string
  /** #438 (D2): a "descrição curta"; a classificação é a `categoria`. */
  tipo: string
  categoria: Categoria
  gravidade: Gravidade
  /** Instante ISO com fuso. Opcional no backend; a tela sempre envia o que exibe. */
  ocorrido_em?: string
  sbar_situacao?: string
  sbar_contexto?: string
  sbar_avaliacao?: string
  sbar_recomendacao?: string
  providencia?: string
}

export interface Intercorrencia {
  id: string
  residente_id: string
  tipo: string
  /** #438: categoria enumerada (067); o legado volta "outra". */
  categoria?: string | null
  /**
   * Leitura sem a restrição da entrada (IntercorrenciaResponse): registro
   * anterior à C.4 pode vir sem gravidade (null) ou com texto fora de `Gravidade`.
   */
  gravidade: string | null
  /**
   * Leitura devolve o gravado (#110): registro anterior à C.4 pode vir com
   * "Aberta", null ou outro texto. Só `aberta`/`encerrada` têm significado
   * operacional; ver `situacaoForaDoContrato`.
   */
  situacao: string | null
  ocorrido_em?: string | null
  /** Timestamp técnico de criação do registro (registrado_em). */
  data?: string | null
  responsavel?: string | null
  desfecho?: string | null
  sbar_situacao?: string | null
  sbar_contexto?: string | null
  sbar_avaliacao?: string | null
  sbar_recomendacao?: string | null
  providencia?: string | null
  /** #339: estorno. Registro estornado continua no histórico e não vale como atual. */
  estornado_em?: string | null
  estornado_por_nome?: string | null
  estornado_por?: string | null
  motivo_estorno?: string | null
  substitui_id?: string | null
}

/**
 * Situação fora de `aberta`/`encerrada` (registro legado): o backend não a
 * trata como aberta — fica fora do plantão, dos alertas e da contagem — e a
 * tela não pode apresentá-la como encerrada.
 */
export const situacaoForaDoContrato = (situacao: string | null): boolean =>
  situacao !== 'aberta' && situacao !== 'encerrada'

/** Rótulo da situação: fora do contrato aparece como gravada, sem normalizar. */
export function rotuloSituacao(situacao: string | null): string {
  if (situacao === 'aberta') return 'Aberta'
  if (situacao === 'encerrada') return 'Encerrada'
  return situacao?.trim() ? situacao : 'Situação não informada'
}

/** Tipo vazio ou só espaços (registro legado) não vira texto em branco. */
export const rotuloTipo = (tipo: string | null | undefined): string =>
  tipo?.trim() ? tipo : 'Tipo não informado'

// Teto RÍGIDO do backend: `min(limit, 100)` na listagem de intercorrências
// (main.py). Pedir até 500 é aceito, mas não devolve mais que 100; acima de 500
// ou abaixo de 1 é 422 (#335). Declarado aqui para que a tela avise truncamento em vez de
// omitir registros em silêncio.
export const INTERCORRENCIAS_LIMIT_PADRAO = 100

export interface IntercorrenciasConsultaParams {
  residente_id?: string
  /** #438: filtro opcional pela categoria. */
  categoria?: Categoria
  skip?: number
  limit?: number
}

export async function getIntercorrencias(
  params: IntercorrenciasConsultaParams = {},
): Promise<Intercorrencia[]> {
  const { data } = await api.get<Intercorrencia[]>('/intercorrencias/', { params })
  return data
}

/**
 * #339: intercorrência não é editada. O estorno marca o registro com o motivo e
 * quem estornou (da sessão, no backend); exige `intercorrencias:corrigir`.
 */
export async function estornarIntercorrencia(
  id: string,
  motivo: string,
  substituto?: IntercorrenciaDados,
): Promise<{ estornado: Intercorrencia; substituto: Intercorrencia | null }> {
  // Substituto vai no MESMO pedido: depois do estorno não há como anexá-lo (409).
  const { data } = await api.post<{ estornado: Intercorrencia; substituto: Intercorrencia | null }>(
    `/intercorrencias/${id}/estornar`, substituto ? { motivo, substituto } : { motivo })
  return data
}

export async function registrarIntercorrencia(
  payload: IntercorrenciaPayload,
): Promise<Intercorrencia> {
  const { data } = await api.post<Intercorrencia>('/intercorrencias/', payload)
  return data
}

// ---- Formulário: estado, conversão e validação espelhada ----

export interface FormularioIntercorrencia {
  tipo: string
  /** #438: começa vazia no registro novo, para a escolha ser deliberada. */
  categoria: Categoria | ''
  gravidade: Gravidade
  /** Valor cru do input `datetime-local`, na hora local do dispositivo. */
  ocorridoEm: string
  sbarSituacao: string
  sbarContexto: string
  sbarAvaliacao: string
  sbarRecomendacao: string
  providencia: string
}

/** `YYYY-MM-DDTHH:mm` na hora local — formato exigido por `datetime-local`. */
export function paraInputLocal(instante: Date): string {
  // E1.1 (#371): hora local da ILPI, não do aparelho.
  return paraCampoDataHora(instante)
}

export function formularioVazio(agora: Date = new Date()): FormularioIntercorrencia {
  return {
    tipo: '',
    categoria: '',
    gravidade: 'leve',
    // Default visual "agora": o plantonista costuma registrar no instante do
    // evento e só ajusta quando anota depois.
    ocorridoEm: paraInputLocal(agora),
    sbarSituacao: '',
    sbarContexto: '',
    sbarAvaliacao: '',
    sbarRecomendacao: '',
    providencia: '',
  }
}

export interface ResultadoPayload {
  erro: string | null
  payload: IntercorrenciaPayload | null
}

/**
 * Conteúdo da intercorrência sem residente nem hora (#339: é o `substituto` do
 * estorno, `IntercorrenciaDados` no backend). Residente, ILPI e autor vêm do
 * original e da sessão; sem hora, vale a do original (mesmo fato).
 */
export type IntercorrenciaDados = Omit<IntercorrenciaPayload, 'residente_id' | 'ocorrido_em'>

/** Formulário do substituto: sem hora; gravidade pode vir vazia de registro legado. */
export type FormularioDadosIntercorrencia =
  Omit<FormularioIntercorrencia, 'ocorridoEm' | 'gravidade'> & { gravidade: Gravidade | '' }

const ehGravidade = (valor: unknown): valor is Gravidade => GRAVIDADES.some(g => g.value === valor)

/** Formulário do substituto preenchido com o registro que será estornado (#438: herda a categoria). */
export function formularioDeIntercorrencia(registro: Intercorrencia): FormularioDadosIntercorrencia {
  return {
    tipo: registro.tipo ?? '',
    categoria: ehCategoria(registro.categoria) ? registro.categoria : '',
    gravidade: ehGravidade(registro.gravidade) ? registro.gravidade : '',
    sbarSituacao: registro.sbar_situacao ?? '',
    sbarContexto: registro.sbar_contexto ?? '',
    sbarAvaliacao: registro.sbar_avaliacao ?? '',
    sbarRecomendacao: registro.sbar_recomendacao ?? '',
    providencia: registro.providencia ?? '',
  }
}

export function montarDadosIntercorrencia(
  form: FormularioDadosIntercorrencia,
): { erro: string | null; dados: IntercorrenciaDados | null } {
  const tipo = form.tipo.trim()
  // Espelha `tipo_nao_vazio` e `Field(min_length=1, max_length=100)`.
  if (!ehCategoria(form.categoria)) return { erro: 'Escolha a categoria da intercorrência.', dados: null }
  if (!tipo) return { erro: 'Informe a descrição curta da intercorrência.', dados: null }
  if (tipo.length > 100) return { erro: 'A descrição curta deve ter no máximo 100 caracteres.', dados: null }
  if (!ehGravidade(form.gravidade)) return { erro: 'Informe a gravidade.', dados: null }

  const dados: IntercorrenciaDados = { tipo, categoria: form.categoria, gravidade: form.gravidade }
  const opcionais: [keyof IntercorrenciaDados, string][] = [
    ['sbar_situacao', form.sbarSituacao],
    ['sbar_contexto', form.sbarContexto],
    ['sbar_avaliacao', form.sbarAvaliacao],
    ['sbar_recomendacao', form.sbarRecomendacao],
    ['providencia', form.providencia],
  ]
  for (const [campo, valor] of opcionais) {
    const limpo = valor.trim()
    if (limpo) dados[campo] = limpo as never
  }
  return { erro: null, dados }
}

export function montarPayload(
  residenteId: string,
  form: FormularioIntercorrencia,
  agora: Date = new Date(),
): ResultadoPayload {
  if (!residenteId) return { erro: 'Selecione o residente.', payload: null }

  const { erro, dados } = montarDadosIntercorrencia(form)
  if (erro || !dados) return { erro, payload: null }

  if (!form.ocorridoEm.trim()) {
    return { erro: 'Informe a data e hora da ocorrência.', payload: null }
  }
  const instante = deCampoDataHora(form.ocorridoEm) ?? new Date(Number.NaN)
  if (Number.isNaN(instante.getTime())) {
    return { erro: 'Data e hora da ocorrência inválidas.', payload: null }
  }
  // Espelha a recusa do handler (main.py). O backend continua sendo a autoridade:
  // o relógio do dispositivo pode estar adiantado e o 422 é tratado na tela.
  if (instante.getTime() > agora.getTime()) {
    return { erro: 'A ocorrência não pode estar no futuro.', payload: null }
  }

  const payload: IntercorrenciaPayload = {
    residente_id: residenteId,
    ...dados,
    // toISOString sempre emite UTC com sufixo Z — o backend exige fuso.
    ocorrido_em: instante.toISOString(),
  }

  return { erro: null, payload }
}
