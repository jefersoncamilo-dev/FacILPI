import { formatarHoraDoItem } from './tempo'
import { ROTULO_RESULTADO_DOSE, type AdministracaoRegistrada, type ResultadoDose } from '../services/plantao'

/**
 * Pós-QA E5.8: situação de uma dose do dia, a mesma em qualquer tela.
 * Feita/recusada/não administrada vem do registro vigente (com hora e quem
 * registrou); sem registro, depois do horário é "Atrasada".
 *
 * #437: a dose "se necessário" (origem sob_demanda) nasce com o registro e não
 * tem horário a cumprir: nunca é "Atrasada" nem "Prevista", e não se registra
 * pela lista (o registro novo é o "Dar agora" da seção Se necessário).
 */
export type TomDose = 'feita' | 'nao_feita' | 'atrasada' | 'prevista' | 'pausada' | 'cancelada'

export interface SituacaoDose {
  texto: string
  tom: TomDose
  /** Só item realizado pode ser corrigido. */
  corrigivel: boolean
  /** Sem registro e não cancelada: pode ser registrada. */
  registravel: boolean
}

/** #437: a dose é do SOS (nasceu com o registro "se necessário"). */
export const ehSobDemanda = (dose: { origem?: string | null }) => dose.origem === 'sob_demanda'

/**
 * #437: resumo de uma prescrição SOS para o cartão, a partir do `sos_resumo` do
 * servidor. "Pode a partir de" só aparece enquanto está no futuro; passar dele
 * não bloqueia (o registro pede justificativa, D11).
 */
export function resumoDoSos(
  p: { sos_max_doses_24h?: number | null; sos_resumo?: { pode_a_partir_de?: string | null; administradas_24h?: number } | null },
  agora: Date = new Date(),
): { podeAPartirDe: string | null; contador: string; noMaximo: boolean } {
  const pode = p.sos_resumo?.pode_a_partir_de
  const dadas = p.sos_resumo?.administradas_24h ?? 0
  const maximo = p.sos_max_doses_24h ?? null
  return {
    podeAPartirDe: pode && new Date(pode).getTime() > agora.getTime() ? formatarHoraDoItem(pode, agora) : null,
    contador: maximo ? `${dadas} de ${maximo} nas últimas 24 h` : `${dadas} nas últimas 24 h`,
    noMaximo: maximo !== null && dadas >= maximo,
  }
}

/** R2 (#489): a situação da dose registrada, com a mesma palavra em todas as telas. */
export const rotuloDaDoseRegistrada = (resultado: ResultadoDose) =>
  resultado === 'administrada' ? 'Feita' : ROTULO_RESULTADO_DOSE[resultado]

export function situacaoDaDose(
  dose: { previsto_em: string; situacao: string; pendente: boolean; origem?: string | null; pausada_internacao?: boolean },
  registro: AdministracaoRegistrada | undefined,
  agora: Date = new Date(),
): SituacaoDose {
  if (dose.situacao === 'cancelada') return { texto: 'Cancelada', tom: 'cancelada', corrigivel: false, registravel: false }
  if (registro) {
    const rotulo = rotuloDaDoseRegistrada(registro.resultado)
    const por = registro.executor_nome ? ` por ${registro.executor_nome}` : ''
    return {
      texto: `${rotulo} ${formatarHoraDoItem(registro.ocorrido_em, agora)}${por}`,
      tom: registro.resultado === 'administrada' ? 'feita' : 'nao_feita',
      corrigivel: true,
      registravel: false,
    }
  }
  if (!dose.pendente) return { texto: 'Registrada', tom: 'feita', corrigivel: false, registravel: false }
  if (dose.origem === 'sob_demanda') return { texto: 'Sem registro', tom: 'cancelada', corrigivel: false, registravel: false }
  // #439: dentro da internação a dose fica pausada; não atrasa, mas o registro continua possível.
  if (dose.pausada_internacao) return { texto: 'Pausada (internação)', tom: 'pausada', corrigivel: false, registravel: true }
  return new Date(dose.previsto_em).getTime() < agora.getTime()
    ? { texto: 'Atrasada', tom: 'atrasada', corrigivel: false, registravel: true }
    : { texto: 'Prevista', tom: 'prevista', corrigivel: false, registravel: true }
}
