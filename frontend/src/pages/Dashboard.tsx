import { cloneElement, useEffect, useState, type ReactElement, type ReactNode } from 'react'
import { Link } from 'react-router'
import {
  Activity,
  AlertCircle,
  FileClock,
  Info,
  Package,
  BedDouble,
  BellRing,
  CheckCircle2,
  HeartHandshake,
  ChevronDown,
  ClipboardList,
  DoorOpen,
  NotebookPen,
  Pill,
  TriangleAlert,
  UserRoundPlus,
  Users,
  UsersRound,
  type LucideIcon,
} from 'lucide-react'
import { api } from '../services/api'
import { getPlantao, PLANTAO_LIMIT_PADRAO, rotuloDoItem, type PlantaoItem } from '../services/plantao'
import { getIntercorrenciasSemanais, getResumoDashboard, type DashboardResumo, type SemanaIntercorrencias } from '../services/dashboard'
import {
  CATEGORIAS, destinoDoAlerta, GRAVIDADES as GRAVIDADES_ALERTA, quandoDoAlerta, ROTULO_CATEGORIA, ROTULO_GRAVIDADE as ROTULO_ALERTA,
  type CentralAlertas, type Gravidade,
} from '../services/alertas'
import { useAnimarUmaVez } from '../hooks/useAnimarUmaVez'
import { recarregarCentralAlertas, useCentralAlertas, type EstadoCentral } from '../hooks/useCentralAlertas'
import { ItemAlerta } from '../components/alertas/ItemAlerta'
import { getSinaisVitais, type SinalVital } from '../services/sinaisVitais'
import { getIntercorrencias, GRAVIDADES, rotuloTipo, situacaoForaDoContrato, type Intercorrencia } from '../services/intercorrencias'
import { useAuth } from '../context/AuthContext'
import { usePermissoes } from '../context/PermissoesContext'
import { MetricCard } from '../components/ui/metric-card'
import { Badge, Skeleton } from '../components/ui/feedback'
import { Button } from '../components/ui/button'
import { BarraSegmentada, BarrasHorizontais, BarrasVerticais, Legenda, MiniBarras, percentual, Rosca, type Segmento } from '../components/ui/charts'
import { acoesDoPerfil, type AcaoRapida } from '../components/shell/acoesRapidas'
import { rotuloSituacaoResidente } from '../lib/rotulos'
import { cn } from '../lib/utils'
import { AvisoTransicaoClinica } from '../components/transicao/AvisoTransicaoClinica'
import { useGrausAtivos } from '../hooks/useGrausAtivos'

/**
 * Início (UX-02 / #85; visual UX-11 / #101). Responde à pergunta de quem abre:
 *  - gestão: "Como está minha instituição?" — indicadores do resumo oficial;
 *  - operação: "O que preciso fazer agora?" — pendências do turno primeiro.
 *
 * Todo número e todo gráfico vêm de fonte oficial: GET /dashboard/resumo
 * (contagens no banco, por permissão), a projeção /plantao/ e as listas de
 * sinais vitais e intercorrências. Indisponível nunca vira zero; nada sem fonte
 * é exibido — conformidade e tendências não têm fonte (GAP #71). Alertas têm
 * fonte desde a #107 (GET /central-alertas/, só com `alertas:ler`).
 */

// Indisponível não é zero: sem resposta da fonte, o valor é este traço.
// (Classes completas: o Tailwind não enxerga nomes montados em tempo de execução.)
// Links de texto com alvo de toque >= 24px (WCAG 2.5.8); 32px na prática.
const LINK = 'inline-flex min-h-[32px] items-center text-primary hover:underline'
const COLUNAS_INDICADORES: Record<number, string> = { 1: 'xl:grid-cols-1', 2: 'xl:grid-cols-2', 3: 'xl:grid-cols-3', 4: 'xl:grid-cols-4' }
const INDISPONIVEL = '—'
const HORA = 3600_000
const ACOES_VISIVEIS = 6
const ALERTAS_NO_INICIO = 5

type Carga<T> = { status: 'carregando' } | { status: 'ok'; dados: T } | { status: 'erro' }

type ItemEstoque = { id: string; abaixo_do_minimo: boolean }
type TurnoOpcao = { id: string; nome: string; hora_inicio: string; hora_fim: string; situacao?: string }

/** Teto por regra da central (LIMITE_POR_REGRA em backend/src/application/alertas.py). */
const LIMITE_POR_REGRA = 100
const numero = (n: number) => n.toLocaleString('pt-BR')
const minutosDe = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return (h || 0) * 60 + (m || 0)
}

/**
 * UX-DASH-1: o item do plantão cai no turno pela hora local da ILPI (turno que
 * vira a noite, ex. 19:00–07:00, também vale). Sem horário — intercorrência
 * aberta — o item vale para todos os turnos.
 */
export function noTurno(item: Pick<PlantaoItem, 'previsto_em'>, turno: Pick<TurnoOpcao, 'hora_inicio' | 'hora_fim'>): boolean {
  if (!item.previsto_em) return true
  const partes = new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'America/Sao_Paulo' })
    .formatToParts(new Date(item.previsto_em))
  const valor = (tipo: string) => Number(partes.find(p => p.type === tipo)?.value || 0)
  const t = valor('hour') * 60 + valor('minute')
  const inicio = minutosDe(turno.hora_inicio)
  const fim = minutosDe(turno.hora_fim)
  return inicio <= fim ? t >= inicio && t < fim : t >= inicio || t < fim
}

/**
 * Frase "o que pede ação hoje" do gestor, só com o que a central devolveu.
 * Central indisponível: a frase sai (nunca "nada pendente" sem fonte).
 */
function fraseDeHoje(alertas: Carga<CentralAlertas>, podeDoses: boolean): string | null {
  if (alertas.status !== 'ok') return null
  const conta = (regra: string) => alertas.dados.alertas.filter(a => a.regra === regra).length
  const partes: string[] = []
  const doses = podeDoses ? conta('doses_sem_registro') : 0
  if (doses) partes.push(plural(doses, 'residente com dose sem registro', 'residentes com dose sem registro'))
  const docs = conta('documento_vencendo') + conta('documento_vencido')
  if (docs) partes.push(plural(docs, 'documento vencendo ou vencido', 'documentos vencendo ou vencidos'))
  const criticos = alertas.dados.contagem.critico ?? 0
  if (criticos) partes.push(plural(criticos, 'alerta crítico', 'alertas críticos'))
  if (partes.length) return `Pede ação hoje: ${partes.join(' · ')}.`
  // Sem dose, documento ou crítico, mas com outros alertas: nunca dizer "nada".
  const total = alertas.dados.alertas.length
  return total ? `Para acompanhar hoje: ${plural(total, 'alerta', 'alertas')} na central.` : 'Nada pedindo ação agora.'
}

type ResidenteResumo = { id: string; nome: string; situacao?: string | null; grau_dependencia?: string | null }

const ORIGEM: Record<PlantaoItem['origem'], { rotulo: string; icone: LucideIcon; bolha: string }> = {
  cuidado: { rotulo: 'Cuidado', icone: ClipboardList, bolha: 'bg-brand-soft text-primary' },
  medicacao: { rotulo: 'Medicação', icone: Pill, bolha: 'bg-info-soft text-info' },
  intercorrencia: { rotulo: 'Intercorrência', icone: TriangleAlert, bolha: 'bg-alerta-soft text-alerta-forte' },
}

function saudacao(agora = new Date()): string {
  const hora = Number(new Intl.DateTimeFormat('pt-BR', { hour: 'numeric', hour12: false, timeZone: 'America/Sao_Paulo' }).format(agora))
  if (hora < 12) return 'Bom dia'
  if (hora < 18) return 'Boa tarde'
  return 'Boa noite'
}

function dataPorExtenso(agora = new Date()): string {
  return new Intl.DateTimeFormat('pt-BR', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'America/Sao_Paulo' }).format(agora)
}

// Sem horário previsto só existe para intercorrência aberta: o estado real é
// "Aberta" (UX-11), não "sem hora".
function horaPrevista(iso?: string | null): string {
  if (!iso) return 'Aberta'
  return new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', timeZone: 'America/Sao_Paulo' }).format(new Date(iso))
}

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`

/** Pendências com horário distribuídas nas próximas 12 h (atrasadas contam na 1ª hora). */
export function pendenciasPorHora(itens: PlantaoItem[], agora = Date.now()): { valores: number[]; rotulos: string[] } {
  // Colunas na hora cheia: o rótulo "20h" cobre 20:00–20:59 (o fuso de São Paulo
  // tem deslocamento em horas inteiras, então truncar em UTC dá a mesma hora local).
  const inicio = agora - (agora % HORA)
  const valores = Array.from({ length: 12 }, () => 0)
  const rotulos = valores.map((_, i) => `${new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', timeZone: 'America/Sao_Paulo' }).format(new Date(inicio + i * HORA))}h`)
  for (const item of itens) {
    if (!item.previsto_em) continue
    const indice = Math.max(0, Math.floor((Date.parse(item.previsto_em) - inicio) / HORA))
    if (indice < 12) valores[indice] += 1
  }
  return { valores, rotulos }
}

const SERIES_PENDENCIAS: { origem: PlantaoItem['origem']; rotulo: string; fundo: string; traco: string }[] = [
  { origem: 'medicacao', rotulo: 'Medicação', fundo: 'bg-info', traco: 'stroke-info' },
  { origem: 'cuidado', rotulo: 'Cuidado', fundo: 'bg-brand', traco: 'stroke-brand' },
  { origem: 'intercorrencia', rotulo: 'Intercorrência', fundo: 'bg-alerta', traco: 'stroke-alerta' },
]

/** #275: as mesmas 12 horas de `pendenciasPorHora`, separadas por origem. */
function PendenciasPorHora({ itens, animar = false }: { itens: PlantaoItem[]; animar?: boolean }) {
  const agora = Date.now()
  const { valores, rotulos } = pendenciasPorHora(itens, agora)
  if (!valores.some(v => v > 0)) return null
  const series = SERIES_PENDENCIAS.map(s => ({
    ...s,
    porHora: pendenciasPorHora(itens.filter(i => i.origem === s.origem), agora).valores,
  })).filter(s => s.porHora.some(v => v > 0))
  const colunas = rotulos.map((rotulo, h) => ({
    marca: rotulo,
    descricao: `${rotulo}: ${series.map(s => `${s.rotulo} ${s.porHora[h]}`).join(', ')}`,
    partes: series.map(s => ({ valor: s.porHora[h], fundo: s.fundo })),
  }))
  return (
    <div className="mb-4 space-y-3 border-b border-border pb-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Nas próximas 12 horas</p>
      <BarrasVerticais titulo="Pendências com horário nas próximas 12 horas" colunas={colunas} animar={animar} />
      <Legenda className="sm:grid-cols-3" segmentos={series.map(s => ({
        rotulo: s.rotulo, valor: s.porHora.reduce((n, v) => n + v, 0), fundo: s.fundo, traco: s.traco,
      }))} />
      {itens.length >= PLANTAO_LIMIT_PADRAO && (
        <p className="text-xs text-muted-foreground">Mostrando as primeiras {PLANTAO_LIMIT_PADRAO} pendências; pode haver mais.</p>
      )}
    </div>
  )
}

const PERIODOS_SEMANAS = [8, 12]

/** #275: histórico oficial do backend; erro nunca aparece como semana zerada. */
function IntercorrenciasPorSemana({ animar = false }: { animar?: boolean }) {
  const [carga, setCarga] = useState<Carga<SemanaIntercorrencias[]>>({ status: 'carregando' })
  const [periodo, setPeriodo] = useState(8)

  useEffect(() => {
    let vigente = true
    getIntercorrenciasSemanais()
      .then(dados => { if (vigente) setCarga({ status: 'ok', dados }) })
      .catch(() => { if (vigente) setCarga({ status: 'erro' }) })
    return () => { vigente = false }
  }, [])

  const seletor = (
    <div role="group" aria-label="Período" className="flex gap-1 rounded-lg bg-muted p-0.5">
      {PERIODOS_SEMANAS.map(n => (
        <button key={n} type="button" aria-pressed={periodo === n} onClick={() => setPeriodo(n)}
          className={cn('min-h-[44px] rounded-md px-2.5 text-xs font-semibold', periodo === n ? 'bg-card text-foreground shadow-xs' : 'text-muted-foreground')}>
          {n} semanas
        </button>
      ))}
    </div>
  )

  let corpo: ReactNode
  if (carga.status === 'carregando') corpo = <Carregando />
  else if (carga.status === 'erro') corpo = <Falha titulo="Não foi possível carregar o histórico" texto="Isso não significa que não houve intercorrências." />
  else {
    const semanas = carga.dados.slice(-periodo)
    const total = semanas.reduce((n, s) => n + s.total, 0)
    if (total === 0) corpo = <Vazio icon={TriangleAlert} titulo={`Nenhuma intercorrência nas últimas ${periodo} semanas`} />
    else {
      const colunas = semanas.map((s, i) => {
        const [, mes, dia] = s.inicio.split('-')
        const data = `${dia}/${mes}`
        const atual = i === semanas.length - 1
        return {
          // Com 12 semanas, um rótulo sim, um não, contando da atual: cabe em 360 px.
          marca: periodo > 8 && (semanas.length - 1 - i) % 2 === 1 ? '' : data,
          descricao: `${atual ? 'Esta semana' : `Semana de ${data}`}: ${s.total}`,
          partes: [{ valor: s.total, fundo: 'bg-primary' }],
        }
      })
      const media = (total / semanas.length).toLocaleString('pt-BR', { maximumFractionDigits: 1 })
      corpo = (
        <div className="space-y-3">
          <p className="text-sm text-muted-foreground">{plural(total, 'registro', 'registros')} no período · média de {media} por semana · a última barra é a semana atual, ainda em curso</p>
          <BarrasVerticais titulo="Intercorrências por semana" colunas={colunas} animar={animar} />
        </div>
      )
    }
  }
  // O seletor fica no corpo: ao lado do título, não caberia em 360 px.
  return (
    <Painel titulo="Intercorrências por semana" icone={TriangleAlert}>
      <div className="space-y-3">
        {carga.status === 'ok' && <div className="flex justify-end">{seletor}</div>}
        {corpo}
      </div>
    </Painel>
  )
}

export function Dashboard() {
  const { activeContext } = useAuth()
  const { pode, status: permissoes } = usePermissoes()
  const [resumo, setResumo] = useState<Carga<DashboardResumo>>({ status: 'carregando' })
  const [pendencias, setPendencias] = useState<Carga<PlantaoItem[]>>({ status: 'carregando' })
  const [residentes, setResidentes] = useState<Carga<ResidenteResumo[]>>({ status: 'carregando' })
  const central = useCentralAlertas()
  const [estoque, setEstoque] = useState<Carga<ItemEstoque[]>>({ status: 'carregando' })
  const [turnos, setTurnos] = useState<TurnoOpcao[]>([])
  const [turno, setTurno] = useState('todos')

  const podePlantao = pode('plantao:ler')
  const podeResidentes = pode('residentes:ler')
  // Só com a permissão confirmada pelo backend (indisponível não consulta às cegas).
  const podeAlertas = permissoes === 'ok' && pode('alertas:ler')
  // Perfil de experiência: quem responde pela instituição vê o espelho dela
  // primeiro; quem está no turno vê primeiro o que precisa fazer.
  const gestao = pode('funcionarios:ler') || pode('quartos_leitos:ler') || pode('admissoes:ler')
  // UX-DASH-1: fontes extras do gestor, cada uma só com a própria permissão.
  const podeEstoque = gestao && permissoes === 'ok' && pode('estoque:ler')
  const podeTurnos = gestao && podePlantao && permissoes === 'ok' && (pode('escala:ler') || pode('plantao:registrar'))
  // Doses só com administracoes:ler (o backend também só calcula com ela).
  const podeDoses = pode('administracoes:ler')

  useEffect(() => {
    getResumoDashboard()
      .then(dados => setResumo({ status: 'ok', dados }))
      .catch(() => setResumo({ status: 'erro' }))
  }, [])

  useEffect(() => {
    if (permissoes === 'carregando' || !podePlantao) return
    getPlantao()
      .then(dados => setPendencias({ status: 'ok', dados }))
      .catch(() => setPendencias({ status: 'erro' }))
  }, [permissoes, podePlantao])

  useEffect(() => {
    if (permissoes === 'carregando' || !podeResidentes) return
    api.get<ResidenteResumo[]>('/residentes/')
      .then(r => setResidentes({ status: 'ok', dados: r.data || [] }))
      .catch(() => setResidentes({ status: 'erro' }))
  }, [permissoes, podeResidentes])

  useEffect(() => {
    if (!podeEstoque) return
    api.get<ItemEstoque[]>('/estoque/itens')
      .then(r => setEstoque({ status: 'ok', dados: r.data || [] }))
      .catch(() => setEstoque({ status: 'erro' }))
  }, [podeEstoque])

  // Turnos cadastrados pela ILPI; sem turnos (ou sem leitura) o filtro não aparece.
  useEffect(() => {
    if (!podeTurnos) return
    api.get<TurnoOpcao[]>('/escala/turnos')
      .then(r => setTurnos((r.data || []).filter(t => t.situacao !== 'inativo')))
      .catch(() => setTurnos([]))
  }, [podeTurnos])

  // #117: o mesmo retrato do sino e da Central (uma consulta, mesma ordem).
  useEffect(() => {
    if (podeAlertas) void recarregarCentralAlertas()
  }, [podeAlertas])
  const alertas = cargaDaCentral(central)

  const nomes = new Map((residentes.status === 'ok' ? residentes.dados : []).map(r => [r.id, r.nome]))
  // Movimento só na primeira abertura, quando o resumo responde (ok ou erro).
  const animar = useAnimarUmaVez(resumo.status !== 'carregando')
  const turnoAtivo = turnos.find(t => t.id === turno)
  // O turno filtra só as pendências do plantão; indicadores e alertas valem para a casa toda.
  const pendenciasDoTurno: Carga<PlantaoItem[]> = pendencias.status === 'ok' && turnoAtivo
    ? { status: 'ok', dados: pendencias.dados.filter(i => noTurno(i, turnoAtivo)) }
    : pendencias
  const cards = montarIndicadores({
    resumo, pendencias, gestao, pode, podePlantao, alertas, podeAlertas, estoque: podeEstoque ? estoque : null,
  }).map((c, i) => cloneElement(c as ReactElement<{ animar?: boolean; atraso?: number }>, { animar, atraso: i * 90 }))
  // UX-11: o próprio perfil de acesso define as ações (catálogo por permissão).
  const acoes = permissoes === 'carregando' ? [] : acoesDoPerfil(pode, gestao)

  return (
    <div className="space-y-6">
      <BoasVindas
        ilpi={activeContext?.ilpiNome}
        perfil={activeContext?.perfilNome}
        resumo={resumo}
        pendencias={pendencias}
        gestao={gestao}
        pode={pode}
        acaoHoje={gestao ? fraseDeHoje(alertas, podeDoses) : null}
        atalhos={gestao ? [] : acoes.filter(a => a.destaque)}
      />

      {/* #15 (D3): transição das escritas clínicas do administrador da ILPI. */}
      {activeContext?.scope === 'ilpi' && <AvisoTransicaoClinica podeAtribuir={pode('usuarios:atribuir_perfil')} />}

      {gestao && turnos.length > 0 && <FiltroTurno turnos={turnos} valor={turnoAtivo ? turno : 'todos'} onChange={setTurno} />}

      {cards.length > 0 && (
        <section aria-label="Indicadores" className={`grid grid-cols-2 gap-3 sm:gap-4 ${COLUNAS_INDICADORES[cards.length] ?? 'xl:grid-cols-4'}`}>
          {cards}
        </section>
      )}

      {gestao && podeAlertas && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <Painel
              titulo="Precisa de atenção agora"
              icone={BellRing}
              acao={<Link to="/alertas" className={LINK}>Ver todos os alertas</Link>}
            >
              <TabelaAtencao carga={alertas} />
            </Painel>
          </div>
          <Painel titulo="Pendências por tipo" icone={ClipboardList}>
            <PendenciasPorTipo carga={alertas} animar={animar} />
          </Painel>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {!gestao && podeAlertas && (
            <Painel
              titulo="Precisa de atenção"
              icone={BellRing}
              acao={<Link to="/alertas" className={LINK}>Ver todos os alertas</Link>}
            >
              <PrecisaDeAtencao carga={alertas} />
            </Painel>
          )}
          {podePlantao && (
            <Painel
              titulo="Próximas pendências do turno"
              icone={ClipboardList}
              acao={<Link to="/plantao" className={LINK}>Abrir Meu Plantão</Link>}
            >
              {pendenciasDoTurno.status === 'ok' && <PendenciasPorHora itens={pendenciasDoTurno.dados} animar={animar} />}
              <LinhaDoTempo carga={pendenciasDoTurno} nomes={nomes} vazio={turnoAtivo ? 'Nada pendente neste turno.' : undefined} />
            </Painel>
          )}
          {gestao && <VisaoDaInstituicao resumo={resumo} />}
          {gestao && permissoes === 'ok' && pode('intercorrencias:ler') && <IntercorrenciasPorSemana animar={animar} />}
          {podeResidentes && (
            <Painel
              titulo="Residentes recentes"
              icone={Users}
              acao={<Link to="/residentes" className={LINK}>Ver todos</Link>}
            >
              <ListaResidentes carga={residentes} podeCriar={pode('residentes:criar')} />
            </Painel>
          )}
        </div>

        <div className="space-y-6">
          {acoes.length > 0 && <AcoesRapidas acoes={acoes} />}
          <AtividadeRecente nomes={nomes} />
        </div>
      </div>
    </div>
  )
}

/**
 * Faixa de boas-vindas: saudação, contexto e o "agora" em fatos curtos, só com
 * fontes que a sessão lê. Fonte indisponível sai da frase — nunca vira zero.
 */
function BoasVindas({ ilpi, perfil, resumo, pendencias, gestao, pode, acaoHoje, atalhos }: {
  ilpi?: string | null; perfil?: string | null; resumo: Carga<DashboardResumo>; pendencias: Carga<PlantaoItem[]>
  gestao: boolean; pode: (codigo: string) => boolean; acaoHoje?: string | null; atalhos: AcaoRapida[]
}) {
  // Cada fato leva à sua origem só quando a sessão lê o módulo; senão fica como texto.
  const fatos: { texto: string; icone: LucideIcon; alerta?: boolean; to?: string }[] = []
  const destino = (to: string, permissao: string) => (pode(permissao) ? to : undefined)
  const dados = resumo.status === 'ok' ? resumo.dados : null
  if (dados?.intercorrencias_abertas != null) {
    const n = dados.intercorrencias_abertas
    fatos.push(n > 0
      ? { texto: plural(n, 'intercorrência aberta', 'intercorrências abertas'), icone: TriangleAlert, alerta: true, to: destino('/intercorrencias', 'intercorrencias:ler') }
      : { texto: 'Nenhuma intercorrência aberta', icone: TriangleAlert, to: destino('/intercorrencias', 'intercorrencias:ler') })
  }
  if (pendencias.status === 'ok') {
    const n = pendencias.dados.length
    fatos.push({ texto: n === 0 ? 'Nenhuma pendência no plantão' : plural(n, 'pendência no plantão', 'pendências no plantão'), icone: ClipboardList, to: destino('/plantao', 'plantao:ler') })
  }
  if (dados?.ausencias_ativas && dados.ausencias_ativas.total > 0) {
    fatos.push({ texto: plural(dados.ausencias_ativas.total, 'residente ausente', 'residentes ausentes'), icone: DoorOpen, to: destino('/quartos', 'quartos_leitos:ler') })
  }
  if (gestao && dados?.admissoes_em_andamento) {
    fatos.push({ texto: plural(dados.admissoes_em_andamento, 'admissão em andamento', 'admissões em andamento'), icone: UserRoundPlus, to: destino('/admissoes', 'admissoes:ler') })
  }

  return (
    <section aria-label="Resumo do momento" className="glass relative overflow-hidden rounded-card p-5 sm:p-7">
      <div aria-hidden="true" className="pointer-events-none absolute -right-16 -top-20 size-64 rounded-full bg-brand-soft/40 blur-3xl" />
      <div aria-hidden="true" className="pointer-events-none absolute -bottom-24 right-40 size-56 rounded-full bg-brand-light/30 blur-3xl" />
      <div className="relative flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0 space-y-2">
          <h1 className="text-xs font-semibold uppercase tracking-[0.14em] text-primary">Início</h1>
          <p className="font-display text-titulo-tela text-brand-ink">{saudacao()}!</p>
          <p className="text-apoio text-muted-foreground">{[ilpi, perfil, dataPorExtenso()].filter(Boolean).join(' · ')}</p>
          {acaoHoje && <p className="text-sm font-medium text-foreground">{acaoHoje}</p>}
          {fatos.length > 0 && (
            <ul aria-label="Agora" className="flex flex-wrap gap-1.5 pt-1">
              {fatos.map(f => {
                const estilo = cn('inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold',
                  f.alerta ? 'border-alerta/30 bg-alerta-soft text-alerta-forte' : 'border-brand/30 bg-card/80 text-brand-ink')
                const conteudo = <><f.icone className="size-3.5" aria-hidden="true" />{f.texto}</>
                return (
                  <li key={f.texto} className="inline-flex">
                    {f.to
                      ? <Link to={f.to} className={cn(estilo, 'min-h-[32px] hover:underline')}>{conteudo}</Link>
                      : <span className={estilo}>{conteudo}</span>}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
        {atalhos.length === 0 && (
          <span aria-hidden="true" className="hidden size-20 shrink-0 items-center justify-center rounded-3xl bg-card/70 text-primary shadow-xs ring-1 ring-brand-soft lg:inline-flex">
            <HeartHandshake className="size-10" />
          </span>
        )}
        {atalhos.length > 0 && (
          <div className="flex flex-col gap-2 sm:flex-row lg:shrink-0">
            {atalhos.map(a => (
              <Button key={a.id} asChild size="lg" variant={a.destaque === 'alerta' ? 'alerta' : 'default'} className="shadow-xs">
                <Link to={a.to}><a.icone aria-hidden="true" />{a.rotulo}</Link>
              </Button>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}

function montarIndicadores({
  resumo,
  pendencias,
  gestao,
  pode,
  podePlantao,
  alertas,
  podeAlertas,
  estoque,
}: {
  resumo: Carga<DashboardResumo>
  pendencias: Carga<PlantaoItem[]>
  gestao: boolean
  pode: (chave?: string) => boolean
  podePlantao: boolean
  alertas: Carga<CentralAlertas>
  podeAlertas: boolean
  /** null = a sessão não lê estoque: o cartão não aparece. */
  estoque: Carga<ItemEstoque[]> | null
}): ReactElement[] {
  const carregando = resumo.status === 'carregando'
  const dados = resumo.status === 'ok' ? resumo.dados : null
  const indisponivel = <span>Indisponível no momento</span>
  // Com o resumo em erro, mostra o traço só onde a sessão PODE ler — indicar
  // indisponibilidade de um módulo que ela nem acessa seria ruído.
  const mostrar = (bloco: keyof DashboardResumo, permissao: string) =>
    carregando ? pode(permissao) : dados ? dados[bloco] !== null && dados[bloco] !== undefined : pode(permissao)
  const ocupacao = dados?.ocupacao
  const horas = pendencias.status === 'ok' ? pendenciasPorHora(pendencias.dados) : null

  const admissoes = dados?.admissoes_em_andamento
  const vencendo = alertas.status === 'ok' ? alertas.dados.alertas.filter(a => a.regra === 'documento_vencendo').length : null
  const abaixo = estoque?.status === 'ok' ? estoque.dados.filter(i => i.abaixo_do_minimo).length : null

  const card = {
    // UX-DASH-1: indicadores do gestor (estado em texto + ícone, cor na borda superior).
    admissoes: gestao && mostrar('admissoes_em_andamento', 'admissoes:ler') ? (
      <MetricCard
        key="admissoes"
        icon={UserRoundPlus}
        titulo="Admissões abertas"
        carregando={carregando}
        valor={admissoes != null ? numero(admissoes) : INDISPONIVEL}
        tom={admissoes == null ? 'neutro' : admissoes > 0 ? 'alerta' : 'normal'}
        estado={admissoes == null ? undefined : admissoes > 0 ? { texto: 'Em andamento', icone: TriangleAlert } : { texto: 'Nenhuma em aberto', icone: CheckCircle2 }}
        detalhe={admissoes == null ? indisponivel : undefined}
        acao={<Link to="/admissoes" className={LINK}>Ver admissões</Link>}
      />
    ) : null,
    documentos: gestao && podeAlertas && pode('documentos:ler') ? (
      <MetricCard
        key="documentos"
        icon={FileClock}
        titulo="Documentos vencendo"
        carregando={alertas.status === 'carregando'}
        valor={vencendo == null ? INDISPONIVEL : vencendo >= LIMITE_POR_REGRA ? `${LIMITE_POR_REGRA}+` : numero(vencendo)}
        tom={vencendo == null ? 'neutro' : vencendo > 0 ? 'alerta' : 'normal'}
        estado={vencendo == null ? undefined : vencendo > 0 ? { texto: 'Vencem em breve', icone: TriangleAlert } : { texto: 'Nenhum vencendo', icone: CheckCircle2 }}
        detalhe={vencendo == null ? indisponivel : undefined}
        acao={<Link to="/documentos" className={LINK}>Ver documentos</Link>}
      />
    ) : null,
    estoque: gestao && estoque ? (
      <MetricCard
        key="estoque"
        icon={Package}
        titulo="Estoque abaixo do mínimo"
        carregando={estoque.status === 'carregando'}
        valor={abaixo == null ? INDISPONIVEL : numero(abaixo)}
        tom={abaixo == null ? 'neutro' : abaixo > 0 ? 'alerta' : 'normal'}
        estado={abaixo == null ? undefined : abaixo > 0 ? { texto: 'Repor itens', icone: TriangleAlert } : { texto: 'Estoque em dia', icone: CheckCircle2 }}
        detalhe={abaixo == null ? indisponivel : undefined}
        acao={<Link to="/estoque" className={LINK}>Ver estoque</Link>}
      />
    ) : null,
    pendencias: podePlantao ? (
      <MetricCard
        key="pendencias"
        icon={ClipboardList}
        titulo="Pendências do turno"
        carregando={pendencias.status === 'carregando'}
        valor={pendencias.status === 'ok'
          ? pendencias.dados.length >= PLANTAO_LIMIT_PADRAO ? `${PLANTAO_LIMIT_PADRAO}+` : pendencias.dados.length
          : INDISPONIVEL}
        tom={pendencias.status !== 'ok' ? 'neutro' : pendencias.dados.length > 0 ? 'alerta' : 'normal'}
        visual={horas && horas.valores.some(v => v > 0)
          ? <MiniBarras valores={horas.valores} rotulos={horas.rotulos} titulo="Pendências com horário nas próximas 12 horas" />
          : undefined}
        detalhe={pendencias.status === 'erro' ? indisponivel : 'Próximas 24 horas'}
        acao={<Link to="/plantao" className={LINK}>Ver Meu Plantão</Link>}
      />
    ) : null,
    residentes: mostrar('residentes_total', 'residentes:ler') ? (
      // PH02-03 (#71): "cadastrados", não "ativos" — a situação do residente
      // ainda não é governada (#76); o total é contagem oficial, sem teto.
      <MetricCard
        key="residentes"
        icon={Users}
        titulo="Residentes cadastrados"
        carregando={carregando}
        valor={dados?.residentes_total ?? INDISPONIVEL}
        tom={dados ? 'normal' : 'neutro'}
        visual={dados?.admissoes_em_andamento
          ? <span className="inline-flex rounded-full bg-info-soft px-2.5 py-1 text-xs font-semibold text-info">{dados.admissoes_em_andamento} em admissão</span>
          : undefined}
        detalhe={dados ? undefined : indisponivel}
        acao={<Link to="/residentes" className={LINK}>Ver residentes</Link>}
      />
    ) : null,
    ocupacao: mostrar('ocupacao', 'quartos_leitos:ler') ? (
      // Fonte governada: leitos (ocupado = com residente atual). Nunca derivada
      // do número de residentes.
      <MetricCard
        key="ocupacao"
        icon={BedDouble}
        titulo="Ocupação de leitos"
        carregando={carregando}
        valor={ocupacao ? `${ocupacao.ocupados}/${ocupacao.leitos_ativos}` : INDISPONIVEL}
        tom={ocupacao ? 'normal' : 'neutro'}
        visual={ocupacao && ocupacao.leitos_ativos > 0 ? <BarraSegmentada titulo="Leitos" segmentos={segmentosLeitos(ocupacao)} /> : undefined}
        detalhe={!ocupacao
          ? indisponivel
          : ocupacao.leitos_ativos === 0
            ? 'Nenhum leito ativo cadastrado'
            : `${percentual(ocupacao.ocupados, ocupacao.leitos_ativos)}% ocupados · ${ocupacao.livres} ${ocupacao.livres === 1 ? 'livre' : 'livres'}`}
      />
    ) : null,
    ausencias: mostrar('ausencias_ativas', 'ausencias:ler') ? (
      <MetricCard
        key="ausencias"
        icon={DoorOpen}
        titulo="Ausentes agora"
        carregando={carregando}
        valor={dados?.ausencias_ativas?.total ?? INDISPONIVEL}
        tom={dados?.ausencias_ativas ? 'normal' : 'neutro'}
        detalhe={dados?.ausencias_ativas
          ? `${dados.ausencias_ativas.hospitalizacoes} em hospitalização`
          : indisponivel}
      />
    ) : null,
    intercorrencias: mostrar('intercorrencias_abertas', 'intercorrencias:ler') ? (
      <MetricCard
        key="intercorrencias"
        icon={TriangleAlert}
        titulo="Intercorrências abertas"
        carregando={carregando}
        valor={dados?.intercorrencias_abertas ?? INDISPONIVEL}
        tom={dados?.intercorrencias_abertas == null ? 'neutro' : dados.intercorrencias_abertas > 0 ? 'alerta' : 'normal'}
        detalhe={!dados ? indisponivel : dados.intercorrencias_abertas ? 'Em aberto agora' : 'Nenhuma aberta agora'}
        acao={<Link to="/intercorrencias" className={LINK}>Ver intercorrências</Link>}
      />
    ) : null,
  }

  const ordem: (keyof typeof card)[] = gestao
    // "Escala descoberta" ainda não tem fonte oficial (follow-up): a vaga vai ao próximo indicador.
    ? ['admissoes', 'documentos', 'estoque', 'residentes', 'ocupacao', 'ausencias', 'intercorrencias', 'pendencias']
    : ['pendencias', 'intercorrencias', 'residentes', 'ausencias', 'ocupacao']
  return ordem.map(k => card[k]).filter((c): c is ReactElement => c !== null).slice(0, 4)
}

function segmentosLeitos(o: NonNullable<DashboardResumo['ocupacao']>): Segmento[] {
  return [
    { rotulo: 'Ocupados', valor: o.ocupados, fundo: 'bg-primary', traco: 'stroke-primary' },
    { rotulo: 'Livres', valor: o.livres, fundo: 'bg-brand-light', traco: 'stroke-brand-light' },
    { rotulo: 'Indisponíveis', valor: o.indisponiveis, fundo: 'bg-border', traco: 'stroke-border' },
  ]
}

/** Ações rápidas em blocos (catálogo por permissão; ver components/shell/acoesRapidas). */
function AcoesRapidas({ acoes }: { acoes: AcaoRapida[] }) {
  const [todas, setTodas] = useState(false)
  const visiveis = todas ? acoes : acoes.slice(0, ACOES_VISIVEIS)
  return (
    <Painel titulo="Ações rápidas">
      <ul className="grid grid-cols-2 gap-2">
        {visiveis.map(a => (
          <li key={a.id}>
            <Link
              to={a.to}
              className={cn(
                'group flex h-full min-h-[92px] flex-col justify-between gap-3 rounded-icon p-3 text-apoio font-semibold leading-tight transition duration-150 hover:-translate-y-0.5 hover:shadow-cardHover motion-reduce:transition-none motion-reduce:hover:translate-y-0',
                a.destaque === 'primario' && 'bg-primary text-primary-foreground hover:bg-brand-ink',
                a.destaque === 'alerta' && 'bg-alerta-forte text-primary-foreground hover:bg-alerta-forte/90',
                !a.destaque && 'glass text-foreground hover:shadow-cardHover',
              )}
            >
              <span aria-hidden="true" className={cn('inline-flex size-10 items-center justify-center rounded-xl',
                a.destaque ? 'bg-white/20' : 'bg-brand-soft text-primary shadow-icon')}>
                <a.icone className="size-[18px]" />
              </span>
              {a.rotulo}
            </Link>
          </li>
        ))}
      </ul>
      {acoes.length > ACOES_VISIVEIS && (
        <button type="button" onClick={() => setTodas(t => !t)} aria-expanded={todas}
          className="mt-3 inline-flex min-h-[40px] w-full items-center justify-center gap-1.5 rounded-lg text-sm font-semibold text-primary hover:bg-brand-soft/60">
          {todas ? 'Menos ações' : `Mais ações (${acoes.length - ACOES_VISIVEIS})`}
          <ChevronDown className={cn('size-4 transition-transform', todas && 'rotate-180')} aria-hidden="true" />
        </button>
      )}
    </Painel>
  )
}

const JANELA_ATIVIDADE_H = 12
const ROTULO_GRAVIDADE = Object.fromEntries(GRAVIDADES.map(g => [g.value, g.label])) as Record<string, string>
// Registro legado (#110): a situação aparece como gravada, marcada como fora do
// padrão, para não ser lida como aberta (sem sufixo) nem como encerrada.
const situacaoLegada = (situacao: string | null) =>
  situacao?.trim() ? `situação “${situacao}” (fora do padrão)` : 'situação não informada'

type Registro = { id: string; residenteId: string; quando: number; texto: string; tipo: 'sinal' | 'intercorrencia'; grave?: boolean }

/**
 * Atividade recente no turno (UX-11 / #101): os últimos registros das
 * últimas 12 h, lidos das listas oficiais de sinais vitais e intercorrências
 * — nada criado nem copiado. Cada fonte só é consultada com a própria
 * permissão; fonte que falha vira aviso de visão parcial, nunca "nada".
 */
function AtividadeRecente({ nomes }: { nomes: Map<string, string> }) {
  const { pode } = usePermissoes()
  const podeSinais = pode('sinais_vitais:ler')
  const podeIntercorrencias = pode('intercorrencias:ler')
  const [carga, setCarga] = useState<{ status: 'carregando' } | { status: 'ok'; registros: Registro[]; parcial: boolean }>({ status: 'carregando' })

  useEffect(() => {
    if (!podeSinais && !podeIntercorrencias) return
    let vigente = true
    const desde = Date.now() - JANELA_ATIVIDADE_H * HORA
    const quando = (iso?: string | null) => (iso ? Date.parse(iso) : NaN)
    Promise.allSettled([
      podeSinais ? getSinaisVitais({ limit: 30, vigentes: true }) : Promise.resolve([] as SinalVital[]),
      podeIntercorrencias ? getIntercorrencias({ limit: 30 }) : Promise.resolve([] as Intercorrencia[]),
    ]).then(([sinais, intercorrencias]) => {
      if (!vigente) return
      const registros: Registro[] = []
      if (sinais.status === 'fulfilled') {
        for (const s of sinais.value) registros.push({ id: `s:${s.id}`, residenteId: s.residente_id, quando: quando(s.data), texto: 'Sinais vitais aferidos', tipo: 'sinal' })
      }
      if (intercorrencias.status === 'fulfilled') {
        for (const i of intercorrencias.value) {
          registros.push({
            id: `i:${i.id}`, residenteId: i.residente_id, quando: quando(i.ocorrido_em), tipo: 'intercorrencia', grave: i.gravidade === 'grave',
            texto: `Intercorrência: ${rotuloTipo(i.tipo)}${i.gravidade ? ` (${(ROTULO_GRAVIDADE[i.gravidade] || i.gravidade).toLowerCase()})` : ''}${i.situacao === 'encerrada' ? ' · encerrada' : ''}${situacaoForaDoContrato(i.situacao) ? ` · ${situacaoLegada(i.situacao)}` : ''}`,
          })
        }
      }
      setCarga({
        status: 'ok',
        registros: registros.filter(r => r.quando >= desde).sort((a, b) => b.quando - a.quando).slice(0, 6),
        parcial: sinais.status === 'rejected' || intercorrencias.status === 'rejected',
      })
    })
    return () => { vigente = false }
  }, [podeSinais, podeIntercorrencias])

  if (!podeSinais && !podeIntercorrencias) return null
  return (
    <Painel titulo="Atividade recente no turno" icone={Activity}>
      {carga.status === 'carregando' ? <Carregando /> : (
        <div className="space-y-3">
          {carga.parcial && <p className="text-xs text-alerta-forte">Parte da atividade não pôde ser consultada agora.</p>}
          {carga.registros.length === 0 ? (
            carga.parcial ? null : <Vazio icon={Activity} titulo={`Nenhum sinal vital ou intercorrência nas últimas ${JANELA_ATIVIDADE_H} horas`} texto="Este quadro mostra só sinais vitais e intercorrências. Doses e cuidados ficam em Meu Plantão e na ficha de cada residente." />
          ) : (
            <ul className="relative space-y-0.5">
              {/* Trilho da linha do tempo, atrás dos pontos. */}
              <span aria-hidden="true" className="absolute bottom-4 left-[4.1rem] top-4 w-px bg-border" />
              {carga.registros.map(r => (
                <li key={r.id} className="relative">
                  {/* A linha inteira leva ao prontuário: alvo de toque de 44px. */}
                  <Link to={`/residentes/${r.residenteId}`} className="-mx-2 flex min-h-[44px] items-center gap-3 rounded-lg px-2 py-2 hover:bg-muted">
                    <span className="w-12 shrink-0 text-sm font-semibold tabular-nums text-foreground">{horaPrevista(new Date(r.quando).toISOString())}</span>
                    <span aria-hidden="true" className={cn('relative size-2.5 shrink-0 rounded-full ring-4 ring-card',
                      r.tipo === 'sinal' ? 'bg-brand' : r.grave ? 'bg-critico' : 'bg-alerta')} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm text-foreground">{r.texto}</span>
                      <span className="block truncate text-xs text-muted-foreground">{nomes.get(r.residenteId) || 'Abrir prontuário'}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Painel>
  )
}

function cargaDaCentral(central: EstadoCentral): Carga<CentralAlertas> {
  if (central.status === 'ok') return { status: 'ok', dados: central.dados }
  if (central.status === 'carregando' && central.dados) return { status: 'ok', dados: central.dados }
  if (central.status === 'erro' || central.status === 'proibido') return { status: 'erro' }
  return { status: 'carregando' }
}

function FiltroTurno({ turnos, valor, onChange }: { turnos: TurnoOpcao[]; valor: string; onChange: (id: string) => void }) {
  const opcoes = [{ id: 'todos', nome: 'Todos' }, ...turnos]
  return (
    <section aria-label="Filtro de turno" className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <div role="group" aria-label="Turno" className="flex w-fit max-w-full flex-wrap gap-1 rounded-lg bg-muted p-0.5">
        {opcoes.map(t => (
          <button key={t.id} type="button" aria-pressed={valor === t.id} onClick={() => onChange(t.id)}
            className={cn('min-h-[44px] rounded-md px-3 text-sm font-semibold', valor === t.id ? 'bg-card text-foreground shadow-xs' : 'text-muted-foreground')}>
            {t.nome}
          </button>
        ))}
      </div>
      <p className="text-xs text-muted-foreground sm:max-w-xs sm:text-right">
        O turno filtra as pendências do plantão. Indicadores, alertas e ocupação valem para a casa toda.
      </p>
    </section>
  )
}

const GRAVIDADE_VISUAL: Record<Gravidade, { icone: LucideIcon; variante: 'danger' | 'warning' | 'neutral' }> = {
  critico: { icone: AlertCircle, variante: 'danger' },
  atencao: { icone: TriangleAlert, variante: 'warning' },
  aviso: { icone: Info, variante: 'neutral' },
}

/** UX-DASH-1: "Precisa de atenção agora" do gestor em tabela — gravidade sempre com ícone e texto. */
function TabelaAtencao({ carga }: { carga: Carga<CentralAlertas> }) {
  if (carga.status === 'carregando') return <Carregando />
  if (carga.status === 'erro') {
    return <Falha titulo="Não foi possível carregar os alertas" texto="Isso não significa que não há pendências." />
  }
  const { alertas, fuso } = carga.dados
  if (alertas.length === 0) {
    return <Vazio icon={CheckCircle2} titulo="Nada pendente agora." texto="Quando algo ficar pendente, vencer ou sair do combinado, aparece aqui." />
  }
  const agora = new Date()
  const resto = alertas.length - ALERTAS_NO_INICIO
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        {GRAVIDADES_ALERTA.map(g => `${ROTULO_ALERTA[g]}: ${carga.dados.contagem[g]}`).join(' · ')}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Alertas que precisam de atenção agora, os mais graves primeiro</caption>
          <thead className="text-xs uppercase tracking-wide text-muted-foreground">
            <tr className="border-b border-border">
              <th scope="col" className="py-2 pr-3 font-semibold">Gravidade</th>
              <th scope="col" className="py-2 pr-3 font-semibold">O que</th>
              <th scope="col" className="py-2 font-semibold">Quando</th>
            </tr>
          </thead>
          <tbody>
            {alertas.slice(0, ALERTAS_NO_INICIO).map(a => {
              const g = GRAVIDADE_VISUAL[a.gravidade]
              return (
                <tr key={a.id} className="border-b border-border last:border-0">
                  <td className="py-1 pr-3 align-middle">
                    <Badge variant={g.variante}><g.icone className="size-3.5" aria-hidden="true" />{ROTULO_ALERTA[a.gravidade]}</Badge>
                  </td>
                  <td className="py-1 pr-3">
                    <Link to={destinoDoAlerta(a).to} className="flex min-h-[44px] flex-col justify-center hover:underline">
                      <span className="font-medium text-foreground">{a.titulo}</span>
                      {a.residente_nome && <span className="text-xs text-muted-foreground">{a.residente_nome}</span>}
                    </Link>
                  </td>
                  <td className="py-1 text-xs text-muted-foreground">{quandoDoAlerta(a, agora, fuso) ?? '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {resto > 0 && <p className="text-xs text-muted-foreground">E mais {plural(resto, 'alerta', 'alertas')} na central.</p>}
    </div>
  )
}

/** UX-DASH-1: alertas da central por categoria (casa toda; o turno não filtra). */
function PendenciasPorTipo({ carga, animar }: { carga: Carga<CentralAlertas>; animar: boolean }) {
  if (carga.status === 'carregando') return <Carregando />
  if (carga.status === 'erro') {
    return <Falha titulo="Não foi possível carregar as pendências" texto="Isso não significa que não há pendências." />
  }
  const linhas = CATEGORIAS.map(c => ({
    rotulo: ROTULO_CATEGORIA[c], valor: carga.dados.alertas.filter(a => a.categoria === c).length, fundo: 'bg-primary',
  }))
  if (linhas.every(l => l.valor === 0)) return <Vazio icon={CheckCircle2} titulo="Nada pendente agora." />
  return <BarrasHorizontais titulo="Pendências por tipo" linhas={linhas} animar={animar} />
}

/** #107: os primeiros alertas da central (críticos antes), da mesma fonte oficial. */
function PrecisaDeAtencao({ carga }: { carga: Carga<CentralAlertas> }) {
  if (carga.status === 'carregando') return <Carregando />
  if (carga.status === 'erro') {
    return <Falha titulo="Não foi possível carregar os alertas" texto="Isso não significa que não há pendências." />
  }
  const { alertas, contagem } = carga.dados
  if (alertas.length === 0) {
    return <Vazio icon={CheckCircle2} titulo="Nada pedindo atenção agora" texto="Quando algo ficar pendente, vencer ou sair do combinado, aparece aqui." />
  }
  const resto = alertas.length - ALERTAS_NO_INICIO
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        {GRAVIDADES_ALERTA.map(g => `${ROTULO_ALERTA[g]}: ${contagem[g]}`).join(' · ')}
      </p>
      <ul className="space-y-2">
        {alertas.slice(0, ALERTAS_NO_INICIO).map(a => <li key={a.id}><ItemAlerta alerta={a} compacto fuso={carga.dados.fuso} /></li>)}
      </ul>
      {resto > 0 && <p className="text-xs text-muted-foreground">E mais {plural(resto, 'alerta', 'alertas')} na central.</p>}
    </div>
  )
}

function Painel({ titulo, acao, icone: Icone, children }: { titulo: string; acao?: ReactNode; icone?: LucideIcon; children: ReactNode }) {
  return (
    <section className="glass rounded-card" aria-label={titulo}>
      <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3 sm:px-5">
        <h2 className="flex items-center gap-2 font-display text-titulo-secao text-brand-ink">
          {Icone && (
            <span aria-hidden="true" className="inline-flex size-7 items-center justify-center rounded-lg bg-brand-soft text-primary">
              <Icone className="size-4" />
            </span>
          )}
          {titulo}
        </h2>
        {acao && <div className="shrink-0 text-sm font-semibold">{acao}</div>}
      </header>
      <div className="p-4 sm:p-5">{children}</div>
    </section>
  )
}

function Vazio({ icon: Icon, titulo, texto, children }: { icon: LucideIcon; titulo: string; texto?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center py-6 text-center">
      <span aria-hidden="true" className="mb-3 inline-flex size-12 items-center justify-center rounded-full bg-brand-soft text-primary">
        <Icon className="size-6" />
      </span>
      <p className="text-sm font-medium text-foreground">{titulo}</p>
      {texto && <p className="mt-1 max-w-sm text-xs text-muted-foreground">{texto}</p>}
      {children}
    </div>
  )
}

function Falha({ titulo, texto }: { titulo: string; texto: string }) {
  return (
    <div role="alert" className="flex flex-col items-center py-6 text-center">
      <span aria-hidden="true" className="mb-3 inline-flex size-12 items-center justify-center rounded-full bg-alerta-soft text-alerta-forte">
        <TriangleAlert className="size-6" />
      </span>
      <p className="text-sm font-medium text-foreground">{titulo}</p>
      <p className="mt-1 text-xs text-muted-foreground">{texto}</p>
    </div>
  )
}

function Carregando() {
  return (
    <div className="space-y-3" aria-hidden="true">
      {[0, 1, 2].map(i => <Skeleton key={i} className="h-12 w-full" />)}
    </div>
  )
}

/** Próximas pendências como linha do tempo: hora, origem colorida e o "agora". */
function LinhaDoTempo({ carga, nomes, vazio }: { carga: Carga<PlantaoItem[]>; nomes: Map<string, string>; vazio?: string }) {
  if (carga.status === 'carregando') return <Carregando />
  if (carga.status === 'erro') {
    return <Falha titulo="Não foi possível carregar as pendências" texto="Isso não significa que não há pendências." />
  }
  if (carga.dados.length === 0) {
    return vazio
      ? <Vazio icon={CheckCircle2} titulo={vazio} texto="Troque o turno para ver as outras pendências." />
      : <Vazio icon={ClipboardList} titulo="Nenhuma pendência no período" texto="Cuidados, doses e intercorrências abertas aparecem aqui." />
  }
  const agora = Date.now()
  const itens = carga.dados.slice(0, 6)
  // O marcador "agora" entra antes do primeiro item futuro (ou sem horário).
  const indiceAgora = itens.findIndex(i => !i.previsto_em || Date.parse(i.previsto_em) >= agora)
  return (
    <ol className="relative">
      <span aria-hidden="true" className="absolute bottom-5 left-[4.6rem] top-5 w-px bg-border" />
      {itens.map((item, indice) => {
        const origem = ORIGEM[item.origem]
        const atrasada = !!item.previsto_em && Date.parse(item.previsto_em) < agora
        return (
          <li key={`${item.origem}:${item.registro_id}`} className="relative">
            {indice === indiceAgora && indice > 0 && (
              <div className="flex items-center gap-2 py-1 pl-[3.6rem]">
                <span className="rounded-full bg-primary px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-primary-foreground">Agora</span>
                <span aria-hidden="true" className="h-px flex-1 bg-brand-soft" />
              </div>
            )}
            <div className="flex items-start gap-3 py-2.5">
              <span className={item.previsto_em ? 'w-12 shrink-0 pt-1.5 text-right text-sm font-semibold tabular-nums text-foreground' : 'w-12 shrink-0 pt-1.5 text-right text-xs font-semibold text-alerta-forte'}>
                {horaPrevista(item.previsto_em)}
              </span>
              <span aria-hidden="true" className={cn('relative z-10 inline-flex size-8 shrink-0 items-center justify-center rounded-full ring-4 ring-card', origem.bolha)}>
                <origem.icone className="size-4" />
              </span>
              <div className="min-w-0 flex-1 pt-0.5">
                <p className="text-sm font-medium text-foreground">{rotuloDoItem(item)}</p>
                <p className="truncate text-xs text-muted-foreground">{nomes.get(item.residente_id) || 'Residente'}</p>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1 pt-0.5">
                <Badge variant={item.origem === 'intercorrencia' ? 'warning' : 'neutral'}>{origem.rotulo}</Badge>
                {atrasada && <Badge variant="warning">Atrasada</Badge>}
                {item.prioridade && <Badge variant={item.prioridade === 'alta' ? 'danger' : 'neutral'}>Prioridade {item.prioridade}</Badge>}
              </div>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

const AVATAR = ['bg-accent text-primary', 'bg-info-soft text-info', 'bg-info-soft text-info', 'bg-alerta-soft text-alerta-forte', 'bg-critico-soft text-critico-texto']

function ListaResidentes({ carga, podeCriar }: { carga: Carga<ResidenteResumo[]>; podeCriar: boolean }) {
  // E1.7 (#374): grau oficial confirmado (fonte única), nunca o campo legado do residente.
  const { grauDe } = useGrausAtivos()
  if (carga.status === 'carregando') return <Carregando />
  if (carga.status === 'erro') {
    return <Falha titulo="Não foi possível carregar os residentes" texto="Isso não significa que não há residentes cadastrados." />
  }
  if (carga.dados.length === 0) {
    return (
      <Vazio icon={Users} titulo="Nenhum residente cadastrado">
        {podeCriar && <Link to="/residentes?novo=1" className="btn-primary mt-4 inline-flex">Cadastrar residente</Link>}
      </Vazio>
    )
  }
  return (
    <ul className="grid gap-1 sm:grid-cols-2">
      {carga.dados.slice(0, 6).map(r => (
        <li key={r.id}>
          <Link to={`/residentes/${r.id}`} className="flex min-h-[52px] items-center gap-3 rounded-lg px-2 py-2 transition-colors hover:bg-muted">
            <span aria-hidden="true" className={cn('flex size-10 shrink-0 items-center justify-center rounded-full text-sm font-semibold', AVATAR[(r.nome.charCodeAt(0) || 0) % AVATAR.length])}>
              {r.nome[0]}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium text-foreground">{r.nome}</span>
              {/* PH02-03 (#71): a situação exibida é a real; nenhum selo "Ativo" inventado. */}
              <span className="block truncate text-xs text-muted-foreground">
                {r.situacao ? rotuloSituacaoResidente(r.situacao) : 'Situação não informada'}
                {grauDe(r.id) !== undefined && ` • ${grauDe(r.id) ?? 'Sem grau'}`}
              </span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

/**
 * Espelho da instituição (gestão): leitos por situação em rosca e os processos
 * em andamento em barras — só com as contagens do resumo oficial.
 */
function VisaoDaInstituicao({ resumo }: { resumo: Carga<DashboardResumo> }) {
  if (resumo.status === 'carregando') {
    return <Painel titulo="Processos em andamento" icone={NotebookPen}><Carregando /></Painel>
  }
  if (resumo.status === 'erro') {
    return (
      <Painel titulo="Processos em andamento" icone={NotebookPen}>
        <Falha titulo="Não foi possível carregar os processos" texto="Isso não significa que não há processos em andamento." />
      </Painel>
    )
  }
  const { ocupacao, admissoes_em_andamento: admissoes, planos, equipe } = resumo.dados
  const temProcessos = admissoes !== null || planos !== null || equipe !== null
  if (!ocupacao && !temProcessos) return null
  const Titulo = ({ children }: { children: ReactNode }) => <p className="pb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{children}</p>
  return (
    <div className={cn('grid gap-6', ocupacao && temProcessos && '2xl:grid-cols-2')}>
      {ocupacao && (
        <Painel titulo="Leitos por situação" icone={BedDouble} acao={<Link to="/quartos" className={LINK}>Ver leitos</Link>}>
          {ocupacao.leitos_ativos === 0 ? (
            <Vazio icon={BedDouble} titulo="Nenhum leito ativo cadastrado" />
          ) : (
            <div className="flex flex-col items-center gap-5 sm:flex-row">
              <Rosca titulo="Leitos por situação" segmentos={segmentosLeitos(ocupacao)}
                centro={`${percentual(ocupacao.ocupados, ocupacao.leitos_ativos)}%`} subcentro="ocupados" />
              <Legenda className="w-full" segmentos={segmentosLeitos(ocupacao)} />
            </div>
          )}
        </Painel>
      )}
      {temProcessos && (
        <Painel titulo="Processos em andamento" icone={NotebookPen}>
          <div className="space-y-5">
            {admissoes !== null && (
              <div>
                <Titulo>Admissões</Titulo>
                <Legenda segmentos={[{ rotulo: 'Em andamento', valor: admissoes, fundo: 'bg-info', traco: 'stroke-info' }]} />
              </div>
            )}
            {planos !== null && (() => {
              const segmentos: Segmento[] = [
                { rotulo: 'Vigentes', valor: planos.vigentes, fundo: 'bg-primary', traco: 'stroke-primary' },
                { rotulo: 'Aguardando vigência', valor: planos.aprovados_aguardando_vigencia, fundo: 'bg-brand-light', traco: 'stroke-brand-light' },
                { rotulo: 'Em revisão', valor: planos.em_revisao, fundo: 'bg-alerta', traco: 'stroke-alerta' },
                { rotulo: 'Em elaboração', valor: planos.em_elaboracao, fundo: 'bg-info/70', traco: 'stroke-info/70' },
              ]
              return (
                <div className="space-y-2.5">
                  <Titulo>Plano de cuidados (PAIS)</Titulo>
                  <BarraSegmentada titulo="Planos de cuidados por situação" segmentos={segmentos} />
                  <Legenda segmentos={segmentos} />
                </div>
              )
            })()}
            {equipe !== null && (() => {
              const segmentos: Segmento[] = [
                { rotulo: 'Ativos', valor: equipe.ativos, fundo: 'bg-primary', traco: 'stroke-primary' },
                { rotulo: 'Afastados', valor: equipe.afastados, fundo: 'bg-border', traco: 'stroke-border' },
              ]
              return (
                <div className="space-y-2.5">
                  <Titulo>Equipe</Titulo>
                  <BarraSegmentada titulo="Equipe por situação" segmentos={segmentos} />
                  <Legenda segmentos={segmentos} />
                  <Link to="/equipe" className={`${LINK} text-sm font-semibold`}><UsersRound className="mr-1.5 size-4" aria-hidden="true" />Ver equipe</Link>
                </div>
              )
            })()}
          </div>
        </Painel>
      )}
    </div>
  )
}
