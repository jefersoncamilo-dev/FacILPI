import { formatarHoraDoItem } from './tempo'
import { ROTULO_RESULTADO_DOSE, type AdministracaoRegistrada } from '../services/plantao'

/**
 * Pós-QA E5.8: situação de uma dose do dia, a mesma em qualquer tela.
 * Feita/recusada/não administrada vem do registro vigente (com hora e quem
 * registrou); sem registro, depois do horário é "Atrasada".
 */
export type TomDose = 'feita' | 'nao_feita' | 'atrasada' | 'prevista' | 'cancelada'

export interface SituacaoDose {
  texto: string
  tom: TomDose
  /** Só item realizado pode ser corrigido. */
  corrigivel: boolean
  /** Sem registro e não cancelada: pode ser registrada. */
  registravel: boolean
}

export function situacaoDaDose(
  dose: { previsto_em: string; situacao: string; pendente: boolean },
  registro: AdministracaoRegistrada | undefined,
  agora: Date = new Date(),
): SituacaoDose {
  if (dose.situacao === 'cancelada') return { texto: 'Cancelada', tom: 'cancelada', corrigivel: false, registravel: false }
  if (registro) {
    const rotulo = registro.resultado === 'administrada' ? 'Feita' : ROTULO_RESULTADO_DOSE[registro.resultado]
    const por = registro.executor_nome ? ` por ${registro.executor_nome}` : ''
    return {
      texto: `${rotulo} ${formatarHoraDoItem(registro.ocorrido_em, agora)}${por}`,
      tom: registro.resultado === 'administrada' ? 'feita' : 'nao_feita',
      corrigivel: true,
      registravel: false,
    }
  }
  if (!dose.pendente) return { texto: 'Registrada', tom: 'feita', corrigivel: false, registravel: false }
  return new Date(dose.previsto_em).getTime() < agora.getTime()
    ? { texto: 'Atrasada', tom: 'atrasada', corrigivel: false, registravel: true }
    : { texto: 'Prevista', tom: 'prevista', corrigivel: false, registravel: true }
}
