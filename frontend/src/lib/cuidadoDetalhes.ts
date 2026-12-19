// Sprint 6 (S6.2, #466): tipo de cuidado da intervenção e campos rápidos da execução.
// Espelha backend/src/application/cuidado_detalhes.py. O backend valida pelo tipo da
// intervenção (que ele mesmo lê); a tela só mostra os campos e nunca envia o tipo.
// Tudo opcional e descritivo: nenhum campo classifica o registro como normal/anormal.

export type TipoCuidado = 'banho' | 'troca_fralda' | 'mudanca_decubito' | 'alimentacao' | 'controle_hidrico' | 'outro'

export const TIPOS_CUIDADO: { valor: TipoCuidado; rotulo: string }[] = [
  { valor: 'banho', rotulo: 'Banho' },
  { valor: 'troca_fralda', rotulo: 'Troca de fralda' },
  { valor: 'mudanca_decubito', rotulo: 'Mudança de decúbito' },
  { valor: 'alimentacao', rotulo: 'Alimentação' },
  { valor: 'controle_hidrico', rotulo: 'Controle hídrico' },
  { valor: 'outro', rotulo: 'Outro' },
]

export function rotuloTipoCuidado(valor?: string | null): string {
  return TIPOS_CUIDADO.find(t => t.valor === valor)?.rotulo ?? (valor ? valor.replace(/_/g, ' ') : '')
}

export type ValorDetalhe = boolean | string
export type Detalhes = Record<string, ValorDetalhe>

export interface CampoDetalhe {
  chave: string
  rotulo: string
  opcoes: { valor: ValorDetalhe; rotulo: string }[]
  /** Some (e é limpo) quando o campo indicado tem este valor (ex.: sem diurese, sem aspecto da urina). */
  ocultoSe?: { chave: string; valor: ValorDetalhe }
}

const SIM_NAO = [{ valor: true, rotulo: 'Sim' }, { valor: false, rotulo: 'Não' }]

export const CAMPOS_POR_TIPO: Partial<Record<TipoCuidado, CampoDetalhe[]>> = {
  troca_fralda: [
    { chave: 'diurese', rotulo: 'Diurese', opcoes: SIM_NAO },
    {
      chave: 'volume_urina', rotulo: 'Quantidade', ocultoSe: { chave: 'diurese', valor: false },
      opcoes: [{ valor: 'pouco', rotulo: 'Pouca' }, { valor: 'moderado', rotulo: 'Moderada' }, { valor: 'muito', rotulo: 'Muita' }],
    },
    {
      chave: 'aspecto_urina', rotulo: 'Aspecto da urina', ocultoSe: { chave: 'diurese', valor: false },
      opcoes: [{ valor: 'clara', rotulo: 'Clara' }, { valor: 'concentrada', rotulo: 'Concentrada' },
        { valor: 'avermelhada', rotulo: 'Avermelhada' }, { valor: 'outro', rotulo: 'Outro' }],
    },
    { chave: 'evacuacao', rotulo: 'Evacuação', opcoes: SIM_NAO },
    {
      chave: 'aspecto_fezes', rotulo: 'Aspecto das fezes', ocultoSe: { chave: 'evacuacao', valor: false },
      opcoes: [{ valor: 'formadas', rotulo: 'Formadas' }, { valor: 'pastosas', rotulo: 'Pastosas' },
        { valor: 'liquidas', rotulo: 'Líquidas' }, { valor: 'endurecidas', rotulo: 'Endurecidas' }],
    },
  ],
  mudanca_decubito: [
    {
      chave: 'posicao', rotulo: 'Posição',
      opcoes: [{ valor: 'dorsal', rotulo: 'Dorsal (barriga para cima)' }, { valor: 'lateral_direito', rotulo: 'Lado direito' },
        { valor: 'lateral_esquerdo', rotulo: 'Lado esquerdo' }, { valor: 'sentado', rotulo: 'Sentado ou semi-sentado' },
        { valor: 'ventral', rotulo: 'Ventral (barriga para baixo)' }],
    },
  ],
  banho: [
    {
      chave: 'modalidade', rotulo: 'Como foi',
      opcoes: [{ valor: 'chuveiro', rotulo: 'Chuveiro' }, { valor: 'leito', rotulo: 'No leito' }, { valor: 'assistido', rotulo: 'Assistido' }],
    },
  ],
}

export function camposDoTipo(tipo?: string | null): CampoDetalhe[] {
  return (tipo && CAMPOS_POR_TIPO[tipo as TipoCuidado]) || []
}

export function campoVisivel(campo: CampoDetalhe, detalhes: Detalhes): boolean {
  return !campo.ocultoSe || detalhes[campo.ocultoSe.chave] !== campo.ocultoSe.valor
}

/** Toca uma opção: marca, ou desmarca se já estava marcada; limpa o que deixou de fazer sentido. */
export function alternarDetalhe(tipo: string | null | undefined, detalhes: Detalhes, chave: string, valor: ValorDetalhe): Detalhes {
  const proximo: Detalhes = { ...detalhes }
  if (proximo[chave] === valor) delete proximo[chave]
  else proximo[chave] = valor
  for (const campo of camposDoTipo(tipo)) {
    if (!campoVisivel(campo, proximo)) delete proximo[campo.chave]
  }
  return proximo
}

/** O que vai para a API: só campos do tipo, sem a chave `tipo` (o servidor põe), ou nada. */
export function detalhesParaEnvio(tipo: string | null | undefined, detalhes: Detalhes | null | undefined): Detalhes | undefined {
  if (!detalhes) return undefined
  const permitidos = new Set(camposDoTipo(tipo).map(c => c.chave))
  const limpo = Object.fromEntries(Object.entries(detalhes).filter(([k]) => permitidos.has(k)))
  return Object.keys(limpo).length > 0 ? limpo : undefined
}

/** Detalhes gravados (com `tipo`) de volta para o formulário. */
export function detalhesDoRegistro(detalhes?: Record<string, unknown> | null): Detalhes {
  if (!detalhes) return {}
  return Object.fromEntries(Object.entries(detalhes).filter(([k, v]) => k !== 'tipo' && (typeof v === 'boolean' || typeof v === 'string'))) as Detalhes
}
