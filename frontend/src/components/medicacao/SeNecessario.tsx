import { useEffect, useState } from 'react'
import { HandHeart } from 'lucide-react'
import { getSosAtivos, type Prescricao } from '../../services/medicacao'
import { listarDosesRecentes, mensagemDoRegistroDeDose, type AdministracaoRegistrada } from '../../services/plantao'
import { resumoDoSos } from '../../lib/doses'
import { formatarHoraDoItem } from '../../lib/tempo'
import { cn } from '../../lib/utils'
import { RegistrarDose, type DoseParaRegistrar } from '../plantao/RegistrarDose'

const ROTULO_ULTIMO: Record<string, string> = { administrada: 'dada', recusada: 'recusada', omitida: 'não administrada' }

/** Quem fez o último registro: o registro vigente do SOS do mesmo residente no mesmo instante. */
function quemRegistrou(p: Prescricao, registros: AdministracaoRegistrada[]): string | null {
  const em = p.sos_resumo?.ultimo_registro_em
  if (!em) return null
  const t = new Date(em).getTime()
  const r = registros.find(x => x.residente_id === p.residente_id && x.origem === 'sob_demanda' && !x.estornado_em
    && new Date(x.ocorrido_em).getTime() === t)
  return r?.executor_nome || null
}

/**
 * #437 (Fase B, M4): seção "Se necessário" — as prescrições SOS ativas, com o
 * último registro, "pode a partir de" e o contador de 24 h vindos do servidor
 * (`sos_resumo`, #435), e o "Dar agora". O mesmo componente no cartão de doses
 * (Medicação e prontuário) e no Meu Plantão.
 *
 * O sistema informa e o profissional decide (D11): antes do intervalo mínimo ou
 * no máximo de 24 h o botão continua ativo; o registro mostra a divergência e
 * pede justificativa.
 */
export function SeNecessario({ prescricoes, registros = [], nomeDoMedicamento, nomeResidente, mostrarResidente = false, pode, onRegistrado }: {
  /** Prescrições do residente (ou da ILPI); a seção filtra as SOS ativas. */
  prescricoes: Prescricao[]
  /** Registros recentes (para dizer quem fez o último); sem eles, só a hora. */
  registros?: AdministracaoRegistrada[]
  nomeDoMedicamento: (p: Prescricao) => string
  /** Nome do residente (no diálogo; e no cartão, com `mostrarResidente`). */
  nomeResidente?: (p: Prescricao) => string | undefined
  /** No Meu Plantão a lista é da ILPI: o cartão diz de quem é. */
  mostrarResidente?: boolean
  pode: (chave?: string) => boolean
  onRegistrado?: (mensagem: string) => void
}) {
  const [registrando, setRegistrando] = useState<{ item: DoseParaRegistrar; residente?: string } | null>(null)
  const sos = prescricoes
    .filter(p => p.situacao === 'ativa' && p.tipo_posologia === 'se_necessario')
    .sort((a, b) => (mostrarResidente ? (nomeResidente?.(a) || '').localeCompare(nomeResidente?.(b) || '') : 0) || nomeDoMedicamento(a).localeCompare(nomeDoMedicamento(b)))
  if (!sos.length) return null
  const podeRegistrar = pode('administracoes:criar')

  function paraRegistrar(p: Prescricao): DoseParaRegistrar {
    return {
      origem: 'medicacao', registro_id: p.id, residente_id: p.residente_id, previsto_em: new Date().toISOString(),
      descricao: 'Dose se necessário',
      medicacao: { medicamento: nomeDoMedicamento(p), dose: p.dose, unidade: p.unidade ?? null, via: p.via ?? null },
      sos: { prescricao_id: p.id, indicacao: p.sos_indicacao },
    }
  }

  return (
    <section aria-label="Se necessário" className="space-y-2">
      <h3 className="text-sm font-semibold text-foreground">Se necessário ({sos.length})</h3>
      <ul className="glass divide-y divide-border rounded-card">
        {sos.map(p => {
          const nome = nomeDoMedicamento(p)
          const residente = nomeResidente?.(p)
          const noCartao = mostrarResidente ? residente : undefined
          const r = resumoDoSos(p)
          const ultimoEm = p.sos_resumo?.ultimo_registro_em
          const quem = quemRegistrou(p, registros)
          return (
            <li key={p.id} className="flex flex-wrap items-start gap-x-3 gap-y-2 p-3 text-sm">
              <div className="min-w-0 flex-1 basis-56 space-y-1">
                {noCartao && <p className="font-semibold text-foreground">{noCartao}</p>}
                <p className="font-medium">{nome} — {[p.dose, p.unidade].filter(Boolean).join(' ')}{p.via ? ` · ${p.via}` : ''}</p>
                <p className="text-muted-foreground">Indicação: {p.sos_indicacao || '—'}</p>
                <p className="text-muted-foreground">
                  {ultimoEm
                    ? `Último registro: ${ROTULO_ULTIMO[p.sos_resumo?.ultimo_resultado || ''] || 'registrado'} ${formatarHoraDoItem(ultimoEm)}${quem ? ` por ${quem}` : ''}`
                    : 'Nenhum registro ainda.'}
                </p>
                <p className="flex flex-wrap gap-2">
                  {r.podeAPartirDe && (
                    <span className="inline-flex items-center rounded-full bg-alerta-soft px-2.5 py-1 text-xs font-semibold text-alerta-forte">
                      Pode a partir de {r.podeAPartirDe}
                    </span>
                  )}
                  <span className={cn('inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold',
                    r.noMaximo ? 'bg-alerta-soft text-alerta-forte' : 'bg-muted text-muted-foreground')}>
                    {r.contador}
                  </span>
                </p>
              </div>
              {podeRegistrar && (
                <button type="button"
                  className="inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-lg border border-primary bg-card px-3 text-sm font-semibold text-primary hover:bg-accent"
                  aria-label={`Dar agora ${nome}${noCartao ? ` para ${noCartao}` : ''}`}
                  onClick={() => setRegistrando({ item: paraRegistrar(p), residente })}>
                  <HandHeart className="size-4" aria-hidden="true" /> Dar agora
                </button>
              )}
            </li>
          )
        })}
      </ul>
      <RegistrarDose
        item={registrando?.item ?? null}
        nomeResidente={registrando?.residente}
        onFechar={() => setRegistrando(null)}
        onSalvo={(_, resultado) => { setRegistrando(null); onRegistrado?.(mensagemDoRegistroDeDose(resultado)) }}
      />
    </section>
  )
}

/**
 * #437: a seção "Se necessário" do Meu Plantão — o SOS ativo de todos os
 * residentes da ILPI (o plantão não é de um residente só). Segue os filtros da
 * tela (residente e tipo) e só aparece para quem lê prescrições e registra dose.
 */
export function SeNecessarioDaIlpi({ nomes, residenteId, pode, versao = 0, onRegistrado }: {
  nomes: Record<string, string>
  /** Filtro "residente" da tela; null = todos. */
  residenteId?: string | null
  pode: (chave?: string) => boolean
  versao?: number
  onRegistrado?: (mensagem: string) => void
}) {
  const [prescricoes, setPrescricoes] = useState<Prescricao[]>([])
  const [registros, setRegistros] = useState<AdministracaoRegistrada[]>([])
  const [recargas, setRecargas] = useState(0)
  const visivel = pode('prescricoes:ler') && pode('administracoes:criar')
  const podeLerRegistros = pode('administracoes:ler')

  useEffect(() => {
    if (!visivel) return
    let vivo = true
    getSosAtivos().then(lista => { if (vivo) setPrescricoes(lista) }).catch(() => { if (vivo) setPrescricoes([]) })
    if (podeLerRegistros) {
      listarDosesRecentes(new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString())
        .then(lista => { if (vivo) setRegistros(lista) }).catch(() => { if (vivo) setRegistros([]) })
    }
    return () => { vivo = false }
  }, [visivel, podeLerRegistros, versao, recargas])

  if (!visivel) return null
  return (
    <SeNecessario
      prescricoes={residenteId ? prescricoes.filter(p => p.residente_id === residenteId) : prescricoes}
      registros={registros}
      nomeDoMedicamento={p => p.medicamento_snapshot?.nome || 'Medicamento'}
      nomeResidente={p => nomes[p.residente_id]}
      mostrarResidente
      pode={pode}
      onRegistrado={mensagem => { setRecargas(n => n + 1); onRegistrado?.(mensagem) }}
    />
  )
}
