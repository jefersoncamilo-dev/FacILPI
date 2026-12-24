import { useCallback, useEffect, useState } from 'react'
import { Check, Pencil } from 'lucide-react'
import { listarDosesDoResidente, mensagemDoRegistroDeDose, rotuloDaDose, type AdministracaoRegistrada } from '../../services/plantao'
import { getDosesDoDia, getMedicamentos, getPrescricoes, type DosePrevista, type Medicamento, type Prescricao } from '../../services/medicacao'
import { ehSobDemanda, situacaoDaDose, type TomDose } from '../../lib/doses'
import { formatarHoraDoItem } from '../../lib/tempo'
import { cn } from '../../lib/utils'
import { RegistrarDose, type DoseParaRegistrar } from '../plantao/RegistrarDose'
import { CorrigirUmaDose } from '../plantao/CorrigirDoses'
import { SeNecessario } from './SeNecessario'

const CLASSE_TOM: Record<TomDose, string> = {
  feita: 'bg-accent text-primary',
  nao_feita: 'bg-alerta-soft text-alerta-forte',
  atrasada: 'bg-critico-soft text-critico-texto',
  prevista: 'bg-info-soft text-foreground',
  pausada: 'bg-muted text-muted-foreground',
  cancelada: 'bg-muted text-muted-foreground',
}

const BOTAO = 'inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-lg border border-border bg-card px-3 text-sm font-medium hover:bg-accent'

/**
 * Pós-QA E5.8: as doses de hoje do residente, no mesmo cartão do Meu Plantão:
 * registrar (dar, recusar, não dar) quando está sem registro; "Corrigir" só em
 * item realizado. Mesma fonte (doses previstas e administrações) e mesmos
 * diálogos do plantão.
 *
 * Revalidação 16/12: dose anulada (estorno sem substituto) volta a ficar
 * pendente e mostra a etiqueta "Anulada" (E1.5); a mensagem diz o que foi
 * registrado; doses canceladas de uma versão substituída não se misturam às
 * da versão vigente.
 *
 * #437: a seção "Se necessário" (SOS) fica no mesmo cartão; a dose SOS
 * registrada entra na lista com a etiqueta "Se necessário", nunca "Atrasada".
 */
export function DosesDoDia({ residenteId, nomeResidente, prescricoes, nomeDoMedicamento, pode, versao = 0, onRegistrado }: {
  residenteId: string
  nomeResidente?: string
  prescricoes: Record<string, Prescricao>
  nomeDoMedicamento: (p: Prescricao) => string
  pode: (chave?: string) => boolean
  versao?: number
  /** Depois de registrar ou corrigir (ex.: a aba Hoje recarrega a contagem). */
  onRegistrado?: () => void
}) {
  const [doses, setDoses] = useState<DosePrevista[] | null | 'erro'>(null)
  const [registros, setRegistros] = useState<Record<string, AdministracaoRegistrada>>({})
  const [anulados, setAnulados] = useState<Record<string, AdministracaoRegistrada>>({})
  const [recentes, setRecentes] = useState<AdministracaoRegistrada[]>([])
  const [registrando, setRegistrando] = useState<DoseParaRegistrar | null>(null)
  const [corrigindo, setCorrigindo] = useState<AdministracaoRegistrada | null>(null)
  const [sucesso, setSucesso] = useState('')
  const podeLerRegistros = pode('administracoes:ler')
  const podeRegistrar = pode('administracoes:criar')
  const podeCorrigir = pode('administracoes:corrigir') && podeLerRegistros

  const carregar = useCallback(async () => {
    try {
      const [lista, feitos] = await Promise.all([
        getDosesDoDia(residenteId),
        podeLerRegistros ? listarDosesDoResidente(residenteId) : Promise.resolve([] as AdministracaoRegistrada[]),
      ])
      setDoses(lista)
      // Só o registro vigente conta; o estornado fica no histórico.
      setRegistros(Object.fromEntries(feitos.filter(r => !r.estornado_em).map(r => [r.dose_prevista_id, r])))
      // O backend lista do mais recente ao mais antigo: o primeiro anulado de cada dose vale.
      const anuladosPorDose: Record<string, AdministracaoRegistrada> = {}
      for (const r of feitos) if (r.anulada && !anuladosPorDose[r.dose_prevista_id]) anuladosPorDose[r.dose_prevista_id] = r
      setAnulados(anuladosPorDose)
      setRecentes(feitos)
    } catch {
      setDoses('erro')
    }
  }, [residenteId, podeLerRegistros])

  useEffect(() => { setDoses(null); void carregar() }, [carregar, versao])

  function paraRegistrar(d: DosePrevista): DoseParaRegistrar {
    const p = prescricoes[d.prescricao_id]
    return {
      origem: 'medicacao', registro_id: d.id, residente_id: d.residente_id, previsto_em: d.previsto_em,
      descricao: 'Dose prevista de medicação',
      medicacao: p ? { medicamento: nomeDoMedicamento(p), dose: p.dose, unidade: p.unidade ?? null, via: p.via ?? null } : null,
    }
  }

  // Cancelada por troca de versão: a dose da versão nova é a que vale.
  const visiveis = Array.isArray(doses)
    ? doses.filter(d => !(d.situacao === 'cancelada' && prescricoes[d.prescricao_id]?.situacao === 'substituida'))
    : []

  if (doses === null) return <p className="text-sm text-muted-foreground" role="status">Carregando doses…</p>
  if (doses === 'erro') return <p className="text-sm text-danger">Não foi possível carregar as doses de hoje. Isso não significa que não há doses.</p>

  return (
    <>
      {sucesso && <p role="status" className="text-sm font-medium text-brand">{sucesso}</p>}
      {!visiveis.length ? <p className="text-sm">Nenhuma dose prevista para hoje.</p> : (
      <ul className="glass divide-y divide-border rounded-card">
        {[...visiveis].sort((a, b) => a.previsto_em.localeCompare(b.previsto_em)).map(d => {
          const p = prescricoes[d.prescricao_id]
          const registro = registros[d.id]
          const s = situacaoDaDose(d, registro)
          const nome = p ? rotuloDaDose({ medicamento: nomeDoMedicamento(p), dose: p.dose, unidade: p.unidade ?? null }) : 'Medicação'
          const anulado = !registro && d.situacao !== 'cancelada' ? anulados[d.id] : undefined
          return (
            <li key={d.id} className="flex flex-wrap items-center gap-2 p-3 text-sm">
              <span className="shrink-0 font-semibold">{formatarHoraDoItem(d.previsto_em)}</span>
              <span className="min-w-0 flex-1">{nome}</span>
              {ehSobDemanda(d) && (
                <span className="inline-flex shrink-0 items-center rounded-full bg-brand-soft px-2.5 py-1 text-xs font-semibold text-primary"
                  title={d.motivo_sob_demanda ? `Motivo: ${d.motivo_sob_demanda}` : undefined}>
                  Se necessário
                </span>
              )}
              {anulado && (
                <span className="inline-flex max-w-full items-center rounded-full bg-critico-soft px-2.5 py-1 text-xs font-semibold text-critico-texto"
                  title={anulado.motivo_estorno ? `Motivo: ${anulado.motivo_estorno}` : undefined}>
                  Anulada{anulado.estornado_em ? ` ${formatarHoraDoItem(anulado.estornado_em)}` : ''}{anulado.estornado_por_nome ? ` por ${anulado.estornado_por_nome}` : ''}
                </span>
              )}
              <span className={cn('inline-flex shrink-0 items-center rounded-full px-2.5 py-1 text-xs font-semibold', CLASSE_TOM[s.tom])}>{s.texto}</span>
              {s.registravel && podeRegistrar && (
                <button type="button" className={BOTAO} aria-label={`Registrar ${nome} das ${formatarHoraDoItem(d.previsto_em)}`}
                  onClick={() => { setSucesso(''); setRegistrando(paraRegistrar(d)) }}>
                  <Check className="size-4" aria-hidden="true" /> Registrar
                </button>
              )}
              {s.corrigivel && podeCorrigir && registro && (
                <button type="button" className={BOTAO} aria-label={`Corrigir ${nome} das ${formatarHoraDoItem(d.previsto_em)}`}
                  onClick={() => { setSucesso(''); setCorrigindo(registro) }}>
                  <Pencil className="size-4" aria-hidden="true" /> Corrigir
                </button>
              )}
            </li>
          )
        })}
      </ul>
      )}
      <SeNecessario prescricoes={Object.values(prescricoes)} registros={recentes} nomeDoMedicamento={nomeDoMedicamento}
        nomeResidente={() => nomeResidente} pode={pode}
        onRegistrado={mensagem => { setSucesso(mensagem); void carregar(); onRegistrado?.() }} />
      <RegistrarDose
        item={registrando}
        nomeResidente={nomeResidente}
        onFechar={() => setRegistrando(null)}
        onSalvo={(_, resultado) => { setRegistrando(null); setSucesso(mensagemDoRegistroDeDose(resultado)); void carregar(); onRegistrado?.() }}
        onFalha={() => void carregar()}
      />
      <CorrigirUmaDose
        registro={corrigindo}
        nome={nomeResidente || ''}
        onFechar={() => setCorrigindo(null)}
        onCorrigido={mensagem => { setCorrigindo(null); setSucesso(mensagem); void carregar(); onRegistrado?.() }}
      />
    </>
  )
}

/**
 * Pós-QA E5.8: a mesma lista na aba Medicação do prontuário. Carrega as
 * prescrições do residente (nome, dose e via do cartão) e usa o mesmo cartão.
 */
export function DosesDoDiaDoResidente({ residenteId, nomeResidente, pode, versao = 0, onRegistrado }: {
  residenteId: string
  nomeResidente?: string
  pode: (chave?: string) => boolean
  versao?: number
  onRegistrado?: () => void
}) {
  const [prescricoes, setPrescricoes] = useState<Record<string, Prescricao> | null>(null)
  const [medicamentos, setMedicamentos] = useState<Medicamento[]>([])
  // #437: depois de um registro, o resumo do SOS (último, "pode a partir de", 24 h) muda.
  const [recargas, setRecargas] = useState(0)
  useEffect(() => {
    let vivo = true
    getPrescricoes(residenteId)
      .then(lista => { if (vivo) setPrescricoes(Object.fromEntries(lista.map(p => [p.id, p]))) })
      .catch(() => { if (vivo) setPrescricoes({}) })
    if (pode('medicamentos:ler')) getMedicamentos().then(m => { if (vivo) setMedicamentos(m) }).catch(() => {})
    return () => { vivo = false }
  }, [residenteId, pode, versao, recargas])
  if (!pode('doses_previstas:ler')) return null
  return (
    <section aria-label="Doses de hoje" className="space-y-2">
      <h2 className="text-base font-semibold text-foreground">Doses de hoje</h2>
      {prescricoes === null ? <p className="text-sm text-muted-foreground" role="status">Carregando doses…</p> : (
        <DosesDoDia residenteId={residenteId} nomeResidente={nomeResidente} prescricoes={prescricoes} pode={pode} versao={versao}
          onRegistrado={() => { setRecargas(n => n + 1); onRegistrado?.() }}
          nomeDoMedicamento={p => p.medicamento_snapshot?.nome || medicamentos.find(m => m.id === p.medicamento_id)?.nome || 'Medicamento'} />
      )}
    </section>
  )
}
