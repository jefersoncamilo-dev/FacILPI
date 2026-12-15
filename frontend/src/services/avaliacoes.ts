import { api } from './api'

/**
 * Espelha Avaliações (backend/src/main.py, avaliacoes_router; schemas
 * Avaliacao*) e Grau de dependência (graus_router; GrauDependencia*) — UX-06 / #79.
 *
 * #354/#355: escalas do catálogo (`GET /avaliacoes/instrumentos`) têm pontuação
 * e classificação calculadas NO SERVIDOR a partir das respostas; a tela só
 * mostra uma prévia rotulada e envia `instrumento_codigo` + `respostas`.
 * Fora do catálogo a avaliação continua livre: tipo, instrumento, pontuação e
 * classificação como foram informados (`escore_origem` = "informado").
 * O profissional vem da sessão.
 *
 * O grau de dependência oficial é outra fonte: só existe por confirmação
 * humana explícita (Grau I/II/III + justificativa). A classificação da
 * avaliação entra apenas como sugestão gravada pelo backend.
 */
export interface Avaliacao {
  id: string
  residente_id: string
  tipo: string
  instrumento: string | null
  respostas: string | null
  pontuacao: number | null
  classificacao: string | null
  data: string | null
  validade: string | null
  observacoes: string | null
  profissional: string | null
  created_at: string | null
  /** #339: avaliação não é editada; correção é estorno (com substituto opcional). */
  estornado_em?: string | null
  estornado_por_nome?: string | null
  motivo_estorno?: string | null
  substitui_id?: string | null
  /** #354: escala do catálogo e versão com que foi calculada (null = livre). */
  instrumento_codigo?: string | null
  instrumento_versao?: string | null
  /** Ausente em respostas antigas: vale como "informado". */
  escore_origem?: EscoreOrigem
  /** E1.8 (#374, P8): só a Katz origina grau de dependência. */
  origina_grau?: boolean
  /** E1.8: grau sugerido pela Katz calculada (AVDs com dependência); null se não há cálculo. */
  grau_sugerido?: 'Grau I' | 'Grau II' | 'Grau III' | null
  avd_dependentes?: number | null
}

export type EscoreOrigem = 'calculado' | 'informado'

export interface EscalaOpcao { codigo: string; texto: string; pontos: number }
export interface EscalaItem { codigo: string; texto: string; opcoes: EscalaOpcao[] }
export interface EscalaFaixa { min: number; max: number; classificacao: string }
/** Espelha `EscalaInstrumento` (catálogo versionado no backend). */
export interface Escala {
  codigo: string
  versao: string
  tipo: string
  instrumento: string
  nome: string
  descricao: string
  itens: EscalaItem[]
  faixas: EscalaFaixa[]
  pontuacao_minima: number
  pontuacao_maxima: number
}
/** Respostas da escala: código do item → código da opção. */
export type RespostasEscala = Record<string, string>

export interface NovaAvaliacao {
  residente_id: string
  /** Obrigatório na avaliação livre; com `instrumento_codigo` o servidor grava o canônico. */
  tipo?: string
  instrumento?: string
  pontuacao?: number
  classificacao?: string
  data?: string
  validade?: string
  observacoes?: string
  /** Escala do catálogo: vai só com `respostas`, nunca com pontuação/classificação. */
  instrumento_codigo?: string
  respostas?: RespostasEscala
}

export const GRAUS = ['Grau I', 'Grau II', 'Grau III'] as const
export type Grau = (typeof GRAUS)[number]

export interface GrauDependencia {
  id: string
  residente_id: string
  classificacao: string
  sugestao_classificacao: string | null
  origem: string
  avaliacao_id: string | null
  justificativa: string
  confirmado_em: string | null
  situacao: string
  validade: string | null
}

export const avaliacoesApi = {
  listar: () => api.get<Avaliacao[]>('/avaliacoes/', { params: { limit: 500 } }).then(r => r.data),
  instrumentos: () => api.get<Escala[]>('/avaliacoes/instrumentos').then(r => r.data),
  criar: (dados: NovaAvaliacao) => api.post<Avaliacao>('/avaliacoes/', dados).then(r => r.data),
  // Substituto vai no MESMO pedido: depois do estorno não há como anexá-lo (409).
  estornar: (id: string, motivo: string, substituto?: AvaliacaoDados) =>
    api.post<{ estornado: Avaliacao; substituto: Avaliacao | null }>(
      `/avaliacoes/${id}/estornar`, substituto ? { motivo, substituto } : { motivo }).then(r => r.data),
}

/**
 * Conteúdo da avaliação sem residente nem data (#339: `substituto` do estorno,
 * `AvaliacaoDados` no backend). Sem data, vale a do original (mesmo fato).
 * As respostas registradas seguem com o substituto, como foram gravadas.
 */
export type AvaliacaoDados = Omit<NovaAvaliacao, 'residente_id' | 'data' | 'respostas'> & { respostas?: string | RespostasEscala }

export interface FormularioDadosAvaliacao {
  tipo: string
  instrumento: string
  pontuacao: string
  classificacao: string
  /** `YYYY-MM-DD` (input date). */
  validade: string
  observacoes: string
}

/** Formulário do substituto preenchido com a avaliação que será estornada. */
export function formularioDeAvaliacao(a: Avaliacao): FormularioDadosAvaliacao {
  return {
    tipo: a.tipo ?? '',
    instrumento: a.instrumento ?? '',
    pontuacao: a.pontuacao !== null && a.pontuacao !== undefined ? String(a.pontuacao).replace('.', ',') : '',
    classificacao: a.classificacao ?? '',
    validade: a.validade ? a.validade.slice(0, 10) : '',
    observacoes: a.observacoes ?? '',
  }
}

export function montarDadosAvaliacao(
  f: FormularioDadosAvaliacao,
  respostas?: string | null,
): { erro: string | null; dados: AvaliacaoDados | null } {
  const tipo = f.tipo.trim()
  if (!tipo) return { erro: 'Informe o tipo da avaliação.', dados: null }
  const dados: AvaliacaoDados = { tipo }
  for (const k of ['instrumento', 'classificacao', 'validade', 'observacoes'] as const) {
    if (f[k].trim()) dados[k] = f[k].trim()
  }
  if (f.pontuacao.trim()) {
    const n = Number(f.pontuacao.trim().replace(',', '.'))
    if (!Number.isFinite(n)) return { erro: 'Pontuação deve ser um número.', dados: null }
    dados.pontuacao = n
  }
  if (respostas) dados.respostas = respostas
  return { erro: null, dados }
}

export const grausApi = {
  listar: (residente_id: string) => api.get<GrauDependencia[]>('/graus-dependencia/', { params: { residente_id } }).then(r => r.data),
  confirmarPorAvaliacao: (dados: { residente_id: string; avaliacao_id: string; classificacao: Grau; justificativa: string; validade?: string; ciente_divergencia?: boolean }) =>
    api.post<GrauDependencia>('/graus-dependencia/', { ...dados, origem: 'avaliacao' }).then(r => r.data),
}

/** Data local (YYYY-MM-DD): comparar validade com a data UTC erraria à noite. */
export function hojeLocal(agora = new Date()): string {
  const d = (n: number) => String(n).padStart(2, '0')
  return `${agora.getFullYear()}-${d(agora.getMonth() + 1)}-${d(agora.getDate())}`
}

/** Validade é data: vencida só quando já passou. Sem validade, não se afirma nada. */
export function situacaoValidade(validade: string | null, hoje = hojeLocal()): 'vigente' | 'vencida' | null {
  if (!validade) return null
  return validade.slice(0, 10) < hoje ? 'vencida' : 'vigente'
}

/**
 * `respostas` é texto (JSON quando veio de instrumento estruturado). Mostra
 * pares chave/valor quando for um objeto JSON plano; senão, o texto como está.
 */
export function lerRespostas(respostas: string | null): { pares: [string, string][] } | { texto: string } | null {
  if (!respostas?.trim()) return null
  try {
    const obj = JSON.parse(respostas)
    if (obj && typeof obj === 'object' && !Array.isArray(obj)) {
      const pares = Object.entries(obj).filter(([, v]) => v === null || typeof v !== 'object').map(([k, v]) => [k, v === null ? '—' : String(v)] as [string, string])
      if (pares.length === Object.keys(obj).length) return { pares }
    }
  } catch { /* não é JSON: mostra o texto */ }
  return { texto: respostas }
}

/** "pontuação calculada" (escala do catálogo, pelo servidor) ou "pontuação informada". */
export function origemDoEscore(a: Pick<Avaliacao, 'escore_origem'>): EscoreOrigem {
  return a.escore_origem === 'calculado' ? 'calculado' : 'informado'
}

export const ROTULO_ORIGEM: Record<EscoreOrigem, string> = {
  calculado: 'pontuação calculada',
  informado: 'pontuação informada',
}

/**
 * Prévia do resultado na tela, só quando todos os itens foram respondidos.
 * É prévia: o valor gravado é sempre o que o servidor devolve.
 */
export function previaEscala(escala: Escala, respostas: RespostasEscala):
  { respondidos: number; total: number; pontuacao: number | null; classificacao: string | null } {
  let pontos = 0
  let respondidos = 0
  for (const item of escala.itens) {
    const op = item.opcoes.find(o => o.codigo === respostas[item.codigo])
    if (op) { respondidos++; pontos += op.pontos }
  }
  const total = escala.itens.length
  if (respondidos < total) return { respondidos, total, pontuacao: null, classificacao: null }
  const faixa = escala.faixas.find(f => f.min <= pontos && pontos <= f.max)
  return { respondidos, total, pontuacao: pontos, classificacao: faixa?.classificacao ?? null }
}

const normalizar = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').trim().toLowerCase()

/**
 * Escala do catálogo que corresponde a uma avaliação ou a um pedido por texto
 * (pendência da admissão, alerta de vencida). Pelo código gravado quando há;
 * senão pelo instrumento, nome ou código. Na dúvida, nenhuma (formulário livre).
 */
export function escalaCorrespondente(
  escalas: Escala[], ref: { instrumento_codigo?: string | null; instrumento?: string | null; tipo?: string | null },
): Escala | null {
  if (ref.instrumento_codigo) return escalas.find(e => e.codigo === ref.instrumento_codigo) ?? null
  for (const texto of [ref.instrumento, ref.tipo]) {
    if (!texto?.trim()) continue
    const n = normalizar(texto)
    const achadas = escalas.filter(e => [e.codigo, e.instrumento, e.nome].some(t => normalizar(t) === n))
    if (achadas.length === 1) return achadas[0]
  }
  return null
}

/** Respostas gravadas (texto JSON) de uma escala do catálogo, só as que existem nela. */
export function respostasDaEscala(escala: Escala, respostas: string | null | undefined): RespostasEscala {
  if (!respostas) return {}
  try {
    const obj = JSON.parse(respostas)
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return {}
    const r: RespostasEscala = {}
    for (const item of escala.itens) {
      const v = obj[item.codigo]
      if (typeof v === 'string' && item.opcoes.some(o => o.codigo === v)) r[item.codigo] = v
    }
    return r
  } catch {
    return {}
  }
}
