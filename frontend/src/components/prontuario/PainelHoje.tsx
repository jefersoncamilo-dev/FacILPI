import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { Check, CircleCheck, Clock, HeartPulse, ListTodo, TriangleAlert, type LucideIcon } from 'lucide-react'
import { RegistrarCuidado } from '../plantao/RegistrarCuidado'
import { DosesDoDiaDoResidente } from '../medicacao/DosesDoDia'
import { BalancoHidrico } from './BalancoHidrico'
import { getPlantao, JANELA_ATRASO_PLANTAO_MS, rotuloDoItem, type PlantaoItem } from '../../services/plantao'
import { getSinaisVitais, resumoForaDaFaixa, sinaisMedidos, type SinalVital } from '../../services/sinaisVitais'
import { formatDateTime } from '../../services/api'
import { MetricCard } from '../ui/metric-card'
import { ErrorState, LoadingState } from '../ui/states'
import { cn } from '../../lib/utils'
import { formatarHoraDoItem, mesmoDiaLocal } from '../../lib/tempo'

/**
 * UX-NAV-3: painel do dia do residente (aba Hoje). Só fontes que já existem:
 * GET /plantao/?residente_id= (cuidados, doses e intercorrências abertas) e
 * GET /sinais-vitais/?residente_id= (última aferição). Dose só aparece com
 * administracoes:ler. Pós-QA E5.7: o cuidado também se registra aqui, com o
 * mesmo diálogo do Meu Plantão (mesma API e mesma regra de janela do E1.4).
 * Revalidação 16/12: a fila começa 24 h atrás, como no Meu Plantão (senão nada
 * atrasado aparece), e as doses do dia usam o mesmo cartão da aba Medicação
 * (feitas, recusadas, atrasadas, registrar e corrigir).
 */
type Carga<T> = { status: 'carregando' } | { status: 'ok'; dados: T } | { status: 'erro' } | { status: 'sem_acesso' }

type Situacao = { texto: string; icone: LucideIcon; classe: string }

export function situacaoDoItem(item: PlantaoItem, agora = Date.now()): Situacao {
  if (item.origem === 'intercorrencia') return { texto: 'Em aberto', icone: TriangleAlert, classe: 'bg-alerta-soft text-alerta-forte' }
  if (!item.previsto_em) return { texto: 'Sem horário', icone: Clock, classe: 'bg-muted text-muted-foreground' }
  return new Date(item.previsto_em).getTime() < agora
    ? { texto: 'Atrasado', icone: TriangleAlert, classe: 'bg-critico-soft text-critico-texto' }
    : { texto: 'Previsto', icone: Clock, classe: 'bg-info-soft text-foreground' }
}

const ROTULO_ORIGEM: Record<PlantaoItem['origem'], string> = { cuidado: 'Cuidado', medicacao: 'Dose', intercorrencia: 'Intercorrência' }

/** Hora do item; fora de hoje, com o dia, para não confundir 23:00 de ontem com 23:00 de hoje. */
export function hora(iso?: string | null, agora = new Date()) {
  if (!iso) return '—'
  // E1.1 (#371): fuso da ILPI, igual ao Meu Plantão e à Medicação.
  return formatarHoraDoItem(iso, agora)
}

export function PainelHoje({ residenteId, nomeResidente, pode, versao = 0 }: {
  residenteId: string
  nomeResidente?: string
  pode: (chave?: string) => boolean
  versao?: number
}) {
  const podePlantao = pode('plantao:ler')
  const podeDoses = pode('administracoes:ler')
  // Com a lista de doses do dia, a dose de hoje sai de "O que está previsto" (fica no cartão dela).
  // R4 (#489): a de ontem sem registro e a de amanhã ficam na fila, senão contariam sem aparecer.
  const cartaoDeDoses = podeDoses && pode('doses_previstas:ler')
  const podeSinais = pode('sinais_vitais:ler')
  const [itens, setItens] = useState<Carga<PlantaoItem[]>>({ status: podePlantao ? 'carregando' : 'sem_acesso' })
  const [ultimo, setUltimo] = useState<Carga<SinalVital | null>>({ status: podeSinais ? 'carregando' : 'sem_acesso' })
  const podeRegistrarCuidado = pode('execucoes:criar')
  const [cuidadoAberto, setCuidadoAberto] = useState<PlantaoItem | null>(null)
  const [sucesso, setSucesso] = useState('')

  const carregar = useCallback(() => {
    if (podePlantao) {
      setItens({ status: 'carregando' })
      getPlantao({ residente_id: residenteId, a_partir_de: new Date(Date.now() - JANELA_ATRASO_PLANTAO_MS).toISOString() })
        .then(d => setItens({ status: 'ok', dados: (d || []).filter(i => i.residente_id === residenteId && (podeDoses || i.origem !== 'medicacao')) }))
        .catch(() => setItens({ status: 'erro' }))
    }
    if (podeSinais) {
      setUltimo({ status: 'carregando' })
      getSinaisVitais({ residente_id: residenteId, vigentes: true })
        .then(d => {
          const recente = [...(d || [])].filter(r => r.data).sort((a, b) => new Date(b.data!).getTime() - new Date(a.data!).getTime())[0] ?? null
          setUltimo({ status: 'ok', dados: recente })
        })
        .catch(() => setUltimo({ status: 'erro' }))
    }
  }, [residenteId, podePlantao, podeDoses, podeSinais])

  useEffect(() => { carregar() }, [carregar, versao])

  const todos = itens.status === 'ok' ? itens.dados : []
  const atrasados = todos.filter(i => situacaoDoItem(i).texto === 'Atrasado').length
  const abertas = todos.filter(i => i.origem === 'intercorrencia').length
  const pendentes = todos.filter(i => i.origem !== 'intercorrencia').length
  const lista = cartaoDeDoses ? todos.filter(i => i.origem !== 'medicacao' || (i.previsto_em && !mesmoDiaLocal(i.previsto_em, new Date()))) : todos

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        {podePlantao && (
          <MetricCard
            icon={ListTodo}
            titulo={podeDoses ? 'Cuidados e doses pendentes' : 'Cuidados pendentes'}
            valor={itens.status === 'ok' ? pendentes : '—'}
            carregando={itens.status === 'carregando'}
            tom={atrasados > 0 ? 'critico' : 'normal'}
            estado={itens.status === 'ok' ? (atrasados > 0
              ? { texto: `${atrasados} ${atrasados === 1 ? 'atrasado' : 'atrasados'}`, icone: TriangleAlert }
              : { texto: 'Nada atrasado', icone: CircleCheck }) : undefined}
          />
        )}
        {podePlantao && (
          <MetricCard
            icon={TriangleAlert}
            titulo="Intercorrências abertas"
            valor={itens.status === 'ok' ? abertas : '—'}
            carregando={itens.status === 'carregando'}
            tom={abertas > 0 ? 'alerta' : 'normal'}
            estado={itens.status === 'ok' ? (abertas > 0
              ? { texto: 'Acompanhar', icone: TriangleAlert }
              : { texto: 'Nenhuma aberta', icone: CircleCheck }) : undefined}
          />
        )}
        {podeSinais && (
          <MetricCard
            icon={HeartPulse}
            titulo="Última aferição"
            valor={ultimo.status === 'ok' ? (ultimo.dados ? formatDateTime(ultimo.dados.data) : 'Nenhuma') : '—'}
            carregando={ultimo.status === 'carregando'}
            tom={ultimo.status === 'ok' && ultimo.dados && resumoForaDaFaixa(ultimo.dados) ? 'critico' : 'neutro'}
            estado={ultimo.status === 'ok' && ultimo.dados && resumoForaDaFaixa(ultimo.dados)
              ? { texto: 'Fora da faixa', icone: TriangleAlert } : undefined}
            detalhe={ultimo.status === 'ok' && ultimo.dados
              ? sinaisMedidos(ultimo.dados).map(m => `${m.label}: ${m.texto}${m.alterado ? ' (fora da faixa)' : ''}`).join(' · ')
              : ultimo.status === 'erro' ? 'Não foi possível carregar.' : undefined}
          />
        )}
      </div>

      {podePlantao && (
        <section aria-labelledby="hoje-lista" className="card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="hoje-lista" className="text-base font-semibold text-foreground">O que está previsto</h2>
            <Link to="/plantao" className="inline-flex min-h-[44px] items-center text-sm font-semibold text-primary hover:underline">Abrir o Meu Plantão</Link>
          </div>
          {sucesso && <p role="status" className="text-sm font-medium text-brand">{sucesso}</p>}
          {itens.status === 'carregando' ? (
            <LoadingState label="Carregando o dia do residente…" />
          ) : itens.status === 'erro' ? (
            <ErrorState title="Não foi possível carregar o dia" description="Tente de novo em instantes." onRetry={carregar} />
          ) : lista.length === 0 ? (
            <p className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
              <CircleCheck className="size-5 text-brand" aria-hidden="true" /> Nada pendente para este residente agora.
            </p>
          ) : (
            <ul className="space-y-2">
              {lista.map(item => {
                const s = situacaoDoItem(item)
                return (
                  <li key={`${item.origem}-${item.registro_id}`} className="flex min-h-[52px] flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-muted px-3 py-2">
                    <span className="shrink-0 text-sm font-semibold sm:w-[5.5rem]">{hora(item.previsto_em)}</span>
                    {/* Celular: hora e estado na 1ª linha, a descrição embaixo, inteira. */}
                    <span className="order-last min-w-0 basis-full text-sm sm:order-none sm:flex-1 sm:basis-auto">
                      <span className="text-muted-foreground">{ROTULO_ORIGEM[item.origem]} · </span>{rotuloDoItem(item)}
                    </span>
                    <span className={cn('ml-auto inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold', s.classe)}>
                      <s.icone className="size-3.5" aria-hidden="true" />{s.texto}
                    </span>
                    {item.origem === 'cuidado' && podeRegistrarCuidado && (
                      <button type="button" onClick={() => { setSucesso(''); setCuidadoAberto(item) }}
                        aria-label={`Registrar ${rotuloDoItem(item)}`}
                        className="inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-lg border border-border bg-card px-3 text-sm font-medium hover:bg-accent">
                        <Check className="size-4" aria-hidden="true" /> Registrar
                      </button>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </section>
      )}
      {cartaoDeDoses && (
        <DosesDoDiaDoResidente residenteId={residenteId} nomeResidente={nomeResidente} pode={pode} versao={versao}
          onRegistrado={carregar} />
      )}
      {/* S6.4 (#467): balanço hídrico do residente, para quem tem balanco_hidrico:ler. */}
      {pode('balanco_hidrico:ler') && (
        <BalancoHidrico residenteId={residenteId} nomeResidente={nomeResidente} pode={pode} versao={versao} />
      )}
      <RegistrarCuidado
        item={cuidadoAberto}
        nomeResidente={nomeResidente}
        onFechar={() => setCuidadoAberto(null)}
        onSalvo={() => { setCuidadoAberto(null); setSucesso('Cuidado registrado.'); carregar() }}
        onFalha={carregar}
      />
    </div>
  )
}
