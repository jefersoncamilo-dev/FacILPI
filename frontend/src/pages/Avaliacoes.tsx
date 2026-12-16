import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ClipboardCheck, Loader2, Plus, Search, ShieldCheck } from 'lucide-react'
import { api, formatDate, formatDateTime, mensagemDeErro } from '../services/api'
import {
  avaliacoesApi, escalaCorrespondente, GRAUS, grausApi, lerRespostas, origemDoEscore, respostasDaEscala,
  ROTULO_ORIGEM, situacaoValidade,
  type Avaliacao, type AvaliacaoDados, type Escala, type Grau, type GrauDependencia, type NovaAvaliacao,
  type RespostasEscala,
} from '../services/avaliacoes'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { Button } from '../components/ui/button'
import { Input, Label } from '../components/ui/input'
import { Alert, Badge, Skeleton } from '../components/ui/feedback'
import { Dialog, DialogContent } from '../components/ui/dialog'
import { EmptyState, ErrorState, AcessoNegado } from '../components/ui/states'
import { CamposSubstitutoAvaliacao } from '../components/registro/CamposSubstituto'
import { AvisoEstornado, EstornarRegistro } from '../components/registro/EstornarRegistro'
import { FormularioEscala } from '../components/avaliacoes/FormularioEscala'
import { deCampoDataHora } from '../lib/tempo'
import { CLASSE_DESTAQUE, useCarga, useDestaque } from '../hooks/useCarga'
import { cn } from '../lib/utils'

type ResidenteRef = { id: string; nome: string }
const SELECT = 'flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'
const AREA = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

/** Avaliações (UX-06 / #79). Substitui o placeholder de /avaliacoes. */
export function Avaliacoes() {
  const { pode } = usePermissoesOuPadrao()
  const [params, setParams] = useSearchParams()
  const residenteFiltro = params.get('residente') || ''
  // E3.1: carga comum; a avaliação registrada entra na lista na hora, destacada.
  const { carga, recarregar: carregar, ajustar } = useCarga<Avaliacao[]>(avaliacoesApi.listar, [],
    'Não foi possível carregar as avaliações.')
  const avaliacoes = carga.status === 'ok' ? carga.dados : null
  const erro = carga.status === 'negado' ? 'proibido' : carga.status === 'erro' ? carga.mensagem : null
  const [destaque, destacar] = useDestaque()
  const [residentes, setResidentes] = useState<ResidenteRef[]>([])
  const [busca, setBusca] = useState('')
  const [aberta, setAberta] = useState<Avaliacao | null>(null)
  // ?novo=1&tipo=&instrumento= chega da pendência da admissão: o requisito
  // casa por texto exato, então o formulário já vem com o tipo pedido.
  const [nova, setNova] = useState<Partial<NovaAvaliacao> | null>(() =>
    params.get('novo') ? { residente_id: residenteFiltro, tipo: params.get('tipo') || '', instrumento: params.get('instrumento') || '' } : null)
  const [aviso, setAviso] = useState('')
  // #355: catálogo de escalas. Sem ele (erro), só o registro livre continua possível.
  const [escalas, setEscalas] = useState<Escala[] | null>(null)
  useEffect(() => { avaliacoesApi.instrumentos().then(setEscalas).catch(() => setEscalas([])) }, [])
  // E2.5 (#379, P12): a Katz origina o grau; só aparece para quem pode aplicá-la.
  const escalasPermitidas = escalas === null ? null
    : escalas.filter(e => e.codigo !== 'katz' || pode('avaliacoes:aplicar_katz'))

  // M5 (#177): `?novo=1&id=` chega do alerta de avaliação vencida, que não traz
  // tipo nem instrumento — a nova copia os da avaliação vencida, se visível.
  const idBase = params.get('id')
  const inicialNova = useMemo(() => {
    const base = nova && !nova.tipo && idBase ? avaliacoes?.find(a => a.id === idBase) : undefined
    return base ? { ...nova, tipo: base.tipo, instrumento: base.instrumento || '', instrumento_codigo: base.instrumento_codigo || undefined } : nova
  }, [nova, idBase, avaliacoes])
  useEffect(() => {
    api.get<ResidenteRef[]>('/residentes/').then(r => setResidentes(r.data || [])).catch(() => setResidentes([]))
  }, [])

  const nomes = useMemo(() => new Map(residentes.map(r => [r.id, r.nome])), [residentes])
  const usados = useMemo(() => ({
    tipos: [...new Set((avaliacoes || []).map(a => a.tipo))].sort(),
    instrumentos: [...new Set((avaliacoes || []).map(a => a.instrumento).filter(Boolean) as string[])].sort(),
  }), [avaliacoes])
  const visiveis = useMemo(() => {
    const termo = busca.trim().toLowerCase()
    return (avaliacoes || []).filter(a =>
      (!residenteFiltro || a.residente_id === residenteFiltro)
      && (!termo || [a.tipo, a.instrumento, a.classificacao, nomes.get(a.residente_id)].some(t => t?.toLowerCase().includes(termo))))
  }, [avaliacoes, residenteFiltro, busca, nomes])

  if (erro === 'proibido') return <AcessoNegado oque="as avaliações" />
  if (erro) return <ErrorState title="Não foi possível carregar as avaliações" description={`${erro} Isso não significa que não há avaliações.`} onRetry={carregar} />

  function filtrarResidente(id: string) {
    const p = new URLSearchParams(params)
    if (id) p.set('residente', id)
    else p.delete('residente')
    p.delete('novo'); p.delete('tipo'); p.delete('instrumento'); p.delete('id')
    setParams(p, { replace: true })
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1">
          <h1 className="font-display text-titulo-tela text-brand-ink">Avaliações</h1>
          <p className="text-sm text-muted-foreground">Instrumentos aplicados aos residentes, como foram registrados.</p>
        </div>
        {pode('avaliacoes:criar') && avaliacoes !== null && (
          <Button onClick={() => { setAviso(''); setNova({ residente_id: residenteFiltro }) }}><Plus aria-hidden="true" /> Nova avaliação</Button>
        )}
      </div>

      {aviso && <Alert variant="success">{aviso}</Alert>}

      {avaliacoes === null ? (
        <div className="space-y-3" aria-label="Carregando avaliações">{[0, 1, 2].map(i => <Skeleton key={i} className="h-20" />)}</div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="av-residente">Residente</Label>
              <select id="av-residente" className={SELECT} value={residenteFiltro} onChange={e => filtrarResidente(e.target.value)}>
                <option value="">Todos os residentes</option>
                {[...residentes].sort((a, b) => a.nome.localeCompare(b.nome)).map(r => <option key={r.id} value={r.id}>{r.nome}</option>)}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="av-busca">Buscar</Label>
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                <Input id="av-busca" className="pl-9" placeholder="Tipo, instrumento, classificação…" value={busca} onChange={e => setBusca(e.target.value)} />
              </div>
            </div>
          </div>

          {visiveis.length === 0 ? (
            <EmptyState icon={ClipboardCheck}
              title={avaliacoes.length === 0 ? 'Nenhuma avaliação registrada' : 'Nenhuma avaliação neste filtro'}
              description={avaliacoes.length === 0 ? 'Registre aqui os instrumentos aplicados. Nas escalas do catálogo, o sistema calcula a pontuação e a classificação.' : undefined}
              action={avaliacoes.length === 0 && pode('avaliacoes:criar') ? <Button onClick={() => setNova({ residente_id: residenteFiltro })}><Plus aria-hidden="true" /> Nova avaliação</Button> : undefined} />
          ) : (
            <ul className="space-y-2">
              {visiveis.map(a => {
                const validade = situacaoValidade(a.validade)
                return (
                  <li key={a.id}>
                    <button type="button" onClick={() => { setAviso(''); setAberta(a) }}
                      className={cn('glass flex min-h-[72px] w-full items-start gap-4 rounded-card px-4 py-3 text-left transition-colors hover:border-brand/50 sm:px-5', destaque === a.id && CLASSE_DESTAQUE)}>
                      <span aria-hidden="true" className="mt-0.5 flex size-10 shrink-0 items-center justify-center rounded-full bg-brand-soft text-primary">
                        <ClipboardCheck className="size-5" />
                      </span>
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="font-medium text-foreground">{a.tipo}{a.instrumento ? ` · ${a.instrumento}` : ''}</p>
                          {a.estornado_em && <Badge variant="danger">Estornada</Badge>}
                          {!a.estornado_em && validade === 'vencida' && <Badge variant="warning">Vencida em {formatDate(a.validade)}</Badge>}
                          {!a.estornado_em && validade === 'vigente' && <Badge variant="success">Válida até {formatDate(a.validade)}</Badge>}
                        </div>
                        <p className="text-sm text-foreground">{nomes.get(a.residente_id) || 'Residente'}</p>
                        <p className="text-xs text-muted-foreground">
                          {[formatDateTime(a.data), a.profissional,
                            a.pontuacao !== null ? `${ROTULO_ORIGEM[origemDoEscore(a)]}: ${a.pontuacao}` : null,
                            a.classificacao ? `classificação: ${a.classificacao}` : null].filter(Boolean).join(' · ')}
                        </p>
                      </div>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}

      {/* Com `?id=` espera a lista para o formulário já nascer preenchido. */}
      {inicialNova && pode('avaliacoes:criar') && (!idBase || avaliacoes !== null) && escalasPermitidas !== null && (
        <NovaAvaliacaoDialogo inicial={inicialNova} escalas={escalasPermitidas} residentes={residentes} usados={usados} aoFechar={() => setNova(null)}
          aoCriar={a => {
            setNova(null)
            setAviso(`Avaliação registrada para ${nomes.get(a.residente_id) || 'o residente'}.`)
            filtrarResidente(residenteFiltro)
            ajustar(lista => [a, ...lista.filter(x => x.id !== a.id)])
            destacar(a.id)
            void carregar()
          }} />
      )}
      {aberta && <DetalheAvaliacao avaliacao={aberta} escalas={escalas || []} nome={nomes.get(aberta.residente_id) || 'Residente'} aoFechar={() => setAberta(null)}
        aoEstornar={comSub => {
          setAberta(null)
          setAviso(comSub
            ? 'Avaliação estornada e versão correta registrada. A estornada continua no histórico.'
            : 'Avaliação estornada. Ela continua no histórico; registre a avaliação correta se for o caso.')
          void carregar()
        }} />}
    </div>
  )
}

const LIVRE = 'livre'
// E5.4 (P27, padrão "não implementar classificação"): instrumentos das
// especialidades ainda sem itens, versões e pontos de corte aprovados. Entram
// pelo nome, com pontuação e classificação registradas como aplicadas; o
// sistema não calcula nem classifica.
export const INSTRUMENTOS_SEM_CALCULO = [
  { modo: 'sem-calculo:tug', nome: 'TUG (Timed Up and Go)' },
  { modo: 'sem-calculo:berg', nome: 'Escala de Equilíbrio de Berg' },
  { modo: 'sem-calculo:man', nome: 'MAN (Miniavaliação Nutricional)' },
  { modo: 'sem-calculo:gds15', nome: 'GDS-15 (Escala de Depressão Geriátrica)' },
] as const
// E5.4: observação cognitiva curta, em texto, sem escore.
export const OBSERVACAO_COGNITIVA = 'Observação cognitiva'
const COGNITIVA = 'observacao-cognitiva'
const ASPECTOS_COGNITIVOS = ['Atenção', 'Memória', 'Orientação', 'Fala'] as const

function NovaAvaliacaoDialogo({ inicial, escalas, residentes, usados, aoFechar, aoCriar }: {
  inicial: Partial<NovaAvaliacao>; escalas: Escala[]; residentes: ResidenteRef[]; usados: { tipos: string[]; instrumentos: string[] }
  aoFechar: () => void; aoCriar: (a: Avaliacao) => void
}) {
  // Pedido por texto (pendência da admissão, alerta de vencida) que casa com uma
  // escala do catálogo abre o formulário dela; senão, o registro livre já preenchido.
  const pedida = escalaCorrespondente(escalas, inicial)
  const pediuAlgo = Boolean(inicial.tipo?.trim() || inicial.instrumento?.trim())
  const [modo, setModo] = useState(pedida ? pedida.codigo : pediuAlgo || escalas.length === 0 ? LIVRE : '')
  const escala = escalas.find(e => e.codigo === modo) ?? null
  const semCalculo = INSTRUMENTOS_SEM_CALCULO.find(i => i.modo === modo) ?? null
  const informado = modo === LIVRE || semCalculo !== null
  const [respostas, setRespostas] = useState<RespostasEscala>({})
  const [cognitiva, setCognitiva] = useState<Record<string, string>>({})
  const aspectosPreenchidos = ASPECTOS_COGNITIVOS.filter(a => cognitiva[a]?.trim())
  const [f, setF] = useState({
    residente_id: inicial.residente_id || '', tipo: inicial.tipo || '', instrumento: inicial.instrumento || '',
    pontuacao: '', classificacao: '', data: '', validade: '', observacoes: '',
  })
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)
  const campo = (k: keyof typeof f) => ({ value: f[k], onChange: (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value }) })
  const completa = escala ? escala.itens.every(i => respostas[i.codigo]) : false

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    const dados: NovaAvaliacao = { residente_id: f.residente_id }
    if (escala) {
      // D3 (#354): só as respostas; pontuação e classificação são do servidor.
      if (!completa) { setErro(`Responda os ${escala.itens.length} itens da escala.`); return }
      dados.instrumento_codigo = escala.codigo
      dados.respostas = respostas
    } else if (modo === COGNITIVA) {
      if (!aspectosPreenchidos.length) { setErro('Descreva ao menos um aspecto.'); return }
      dados.tipo = OBSERVACAO_COGNITIVA
      dados.respostas = Object.fromEntries(aspectosPreenchidos.map(a => [a, cognitiva[a].trim()]))
    } else {
      dados.tipo = semCalculo ? semCalculo.nome : f.tipo.trim()
      if (semCalculo) dados.instrumento = semCalculo.nome
      for (const k of (semCalculo ? ['classificacao'] : ['instrumento', 'classificacao']) as ('instrumento' | 'classificacao')[]) {
        if (f[k].trim()) dados[k] = f[k].trim()
      }
      if (f.pontuacao.trim()) {
        const n = Number(f.pontuacao.replace(',', '.'))
        if (!Number.isFinite(n)) { setErro('Pontuação deve ser um número.'); return }
        dados.pontuacao = n
      }
    }
    for (const k of ['validade', 'observacoes'] as const) {
      if (f[k].trim()) dados[k] = f[k].trim()
    }
    // datetime-local é hora local da ILPI (E1.1); em branco, o backend usa agora.
    if (f.data) dados.data = (deCampoDataHora(f.data) ?? new Date(f.data)).toISOString()
    setSalvando(true)
    try {
      aoCriar(await avaliacoesApi.criar(dados))
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível registrar a avaliação.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title="Nova avaliação"
        description={escala ? 'Marque uma opção em cada item. O sistema calcula a pontuação e a classificação ao registrar.'
          : modo === COGNITIVA ? 'Descreva o que observou. Não há pontuação nem classificação.' : 'Registre o instrumento como foi aplicado.'}>
        <form onSubmit={salvar} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="na-residente">Residente</Label>
            <select id="na-residente" required className={SELECT} {...campo('residente_id')}>
              <option value="">Selecione…</option>
              {[...residentes].sort((a, b) => a.nome.localeCompare(b.nome)).map(r => <option key={r.id} value={r.id}>{r.nome}</option>)}
            </select>
          </div>
          {escalas.length > 0 && (
            <div className="space-y-2">
              <Label htmlFor="na-escala">Escala</Label>
              <select id="na-escala" required className={SELECT} value={modo}
                onChange={e => { setModo(e.target.value); setRespostas({}); setErro('') }}>
                <option value="">Selecione…</option>
                {escalas.map(es => <option key={es.codigo} value={es.codigo}>{es.nome}</option>)}
                <optgroup label="Registrar como aplicado (sem cálculo)">
                  {INSTRUMENTOS_SEM_CALCULO.map(i => <option key={i.modo} value={i.modo}>{i.nome}</option>)}
                  <option value={COGNITIVA}>{OBSERVACAO_COGNITIVA} (atenção, memória, orientação, fala)</option>
                </optgroup>
                <option value={LIVRE}>Outra avaliação (registro livre)</option>
              </select>
            </div>
          )}
          {escala && <FormularioEscala key={escala.codigo} id="na-escala-itens" escala={escala} respostas={respostas} aoMudar={setRespostas} />}
          {semCalculo && (
            <Alert variant="info">O sistema ainda não calcula este instrumento: itens e pontos de corte aguardam aprovação. Registre a pontuação e a classificação como foram aplicadas.</Alert>
          )}
          {modo === COGNITIVA && (
            <fieldset className="space-y-3">
              <legend className="text-sm font-medium text-foreground">O que foi observado</legend>
              {ASPECTOS_COGNITIVOS.map(a => (
                <div key={a} className="space-y-2">
                  <Label htmlFor={`na-cog-${a}`}>{a} (opcional)</Label>
                  <textarea id={`na-cog-${a}`} rows={2} className={AREA} value={cognitiva[a] ?? ''}
                    onChange={e => setCognitiva({ ...cognitiva, [a]: e.target.value })} />
                </div>
              ))}
            </fieldset>
          )}
          {informado && (
            <>
              {modo === LIVRE && <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="na-tipo">Tipo</Label>
                  <Input id="na-tipo" required list="na-tipos" {...campo('tipo')} />
                  <datalist id="na-tipos">{usados.tipos.map(t => <option key={t} value={t} />)}</datalist>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="na-instrumento">Instrumento (opcional)</Label>
                  <Input id="na-instrumento" list="na-instrumentos" {...campo('instrumento')} />
                  <datalist id="na-instrumentos">{usados.instrumentos.map(t => <option key={t} value={t} />)}</datalist>
                </div>
              </div>}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="na-pontuacao">Pontuação informada (opcional)</Label>
                  <Input id="na-pontuacao" inputMode="decimal" {...campo('pontuacao')} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="na-classificacao">Classificação (opcional)</Label>
                  <Input id="na-classificacao" {...campo('classificacao')} />
                </div>
              </div>
            </>
          )}
          {modo && (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="na-data">Aplicada em (em branco = agora)</Label>
                  <Input id="na-data" type="datetime-local" {...campo('data')} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="na-validade">Válida até (opcional)</Label>
                  <Input id="na-validade" type="date" {...campo('validade')} />
                </div>
              </div>
              <div className="space-y-2">
                <Label htmlFor="na-observacoes">Observações (opcional)</Label>
                <textarea id="na-observacoes" rows={3} className={AREA} {...campo('observacoes')} />
              </div>
            </>
          )}
          {erro && <Alert variant="error">{erro}</Alert>}
          <Button type="submit" className="w-full"
            disabled={!f.residente_id || !modo || salvando || (modo === LIVRE ? !f.tipo.trim()
              : modo === COGNITIVA ? !aspectosPreenchidos.length : semCalculo ? false : !completa)}>
            {salvando ? <><Loader2 className="animate-spin" aria-hidden="true" /> Registrando…</> : 'Registrar avaliação'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function DetalheAvaliacao({ avaliacao: a, escalas, nome, aoFechar, aoEstornar }: {
  avaliacao: Avaliacao; escalas: Escala[]; nome: string; aoFechar: () => void; aoEstornar: (comSubstituto: boolean) => void
}) {
  const { pode } = usePermissoesOuPadrao()
  const [estornando, setEstornando] = useState(false)
  const origem = origemDoEscore(a)
  // Escala calculada: respostas com o texto do item e da opção, não os códigos.
  const escala = origem === 'calculado' ? escalaCorrespondente(escalas, a) : null
  const respostasEscala = escala ? respostasDaEscala(escala, a.respostas) : null
  const respostas = respostasEscala && Object.keys(respostasEscala).length
    ? { pares: escala!.itens.filter(i => respostasEscala[i.codigo]).map(i => {
      const op = i.opcoes.find(o => o.codigo === respostasEscala[i.codigo])!
      return [i.texto, `${op.texto} (${op.pontos})`] as [string, string]
    }) }
    : lerRespostas(a.respostas)
  const validade = situacaoValidade(a.validade)
  const [graus, setGraus] = useState<GrauDependencia[] | null | 'sem_acesso'>(null)
  const [confirmando, setConfirmando] = useState(false)
  const [resultado, setResultado] = useState<{ tipo: 'success' | 'error'; texto: string } | null>(null)

  const carregarGraus = useCallback(() => {
    if (!pode('grau_dependencia:ler')) { setGraus('sem_acesso'); return }
    grausApi.listar(a.residente_id).then(setGraus).catch(() => setGraus('sem_acesso'))
  }, [a.residente_id, pode])
  useEffect(() => { carregarGraus() }, [carregarGraus])

  const ativo = Array.isArray(graus) ? graus.find(g => g.situacao === 'ativo') || null : null
  const desta = ativo?.avaliacao_id === a.id

  const linhas: [string, string | null][] = [
    ['Residente', nome],
    ['Aplicada em', formatDateTime(a.data)],
    ['Profissional', a.profissional],
    ['Escala', origem === 'calculado' ? `${escala?.nome ?? a.instrumento ?? a.instrumento_codigo}, versão ${a.instrumento_versao ?? '—'}` : null],
    [origem === 'calculado' ? 'Pontuação calculada pelo sistema' : 'Pontuação informada', a.pontuacao !== null ? String(a.pontuacao) : null],
    [origem === 'calculado' ? 'Classificação calculada' : 'Classificação registrada', a.classificacao],
    ['Validade', a.validade ? `${formatDate(a.validade)}${validade === 'vencida' ? ' (vencida)' : ''}` : null],
  ]

  return (
    <Dialog open onOpenChange={o => { if (!o) aoFechar() }}>
      <DialogContent title={`${a.tipo}${a.instrumento ? ` · ${a.instrumento}` : ''}`}>
        <div className="space-y-4">
          <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
            {linhas.filter(([, v]) => v).map(([k, v]) => (
              <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd className="font-medium text-foreground">{v}</dd></div>
            ))}
          </dl>
          {respostas && (
            <section aria-label="Respostas" className="space-y-1.5">
              <h3 className="text-titulo-cartao text-brand-ink">Respostas</h3>
              {'pares' in respostas ? (
                <dl className="divide-y divide-border rounded-lg border border-border text-sm">
                  {respostas.pares.map(([k, v]) => <div key={k} className="flex justify-between gap-3 px-3 py-1.5"><dt className="text-muted-foreground">{k}</dt><dd className="text-right font-medium">{v}</dd></div>)}
                </dl>
              ) : <p className="whitespace-pre-wrap rounded-lg bg-muted px-3 py-2 text-sm">{respostas.texto}</p>}
            </section>
          )}
          {a.observacoes && <p className="whitespace-pre-wrap rounded-lg bg-muted px-3 py-2 text-sm"><strong className="font-semibold">Observações:</strong> {a.observacoes}</p>}

          {a.estornado_em ? (
            <AvisoEstornado estornadoEm={a.estornado_em} motivo={a.motivo_estorno} por={a.estornado_por_nome} formatar={formatDateTime} />
          ) : pode('avaliacoes:corrigir') && (
            estornando ? (
              <EstornarRegistro id="estorno-avaliacao" rotulo="a avaliação"
                estornar={(motivo, sub) => avaliacoesApi.estornar(a.id, motivo, sub as AvaliacaoDados | undefined)}
                aoEstornar={aoEstornar} aoCancelar={() => setEstornando(false)}
                substituto={{
                  rotulo: 'a avaliação correta',
                  campos: aoMudar => <CamposSubstitutoAvaliacao id="estorno-avaliacao-sub" registro={a} escalas={escalas} aoMudar={aoMudar} />,
                }} />
            ) : (
              <Button variant="outline" size="sm" className="h-10" onClick={() => setEstornando(true)}>Estornar avaliação</Button>
            )
          )}

          {graus !== 'sem_acesso' && !a.estornado_em && (
            <section aria-label="Grau de dependência" className="space-y-2 rounded-lg border border-border p-3">
              <h3 className="flex items-center gap-2 text-titulo-cartao text-brand-ink"><ShieldCheck className="size-4 text-primary" aria-hidden="true" /> Grau de dependência oficial</h3>
              {graus === null ? <Skeleton className="h-5 w-40" /> : (
                <p className="text-sm text-foreground">
                  {ativo ? <>{ativo.classificacao}{desta ? ', confirmado a partir desta avaliação' : ''}{ativo.confirmado_em ? ` · desde ${formatDate(ativo.confirmado_em)}` : ''}</> : 'Não definido'}
                </p>
              )}
              {resultado && <Alert variant={resultado.tipo}>{resultado.texto}</Alert>}
              {/* E1.8 (#374, P8): só a Katz origina grau; Lawton e as demais não oferecem confirmar. */}
              {Array.isArray(graus) && !desta && a.origina_grau && pode('grau_dependencia:criar') && !confirmando && (
                <Button variant="outline" size="sm" className="h-10" onClick={() => { setResultado(null); setConfirmando(true) }}>Confirmar grau a partir desta avaliação</Button>
              )}
              {confirmando && (
                <ConfirmarGrau avaliacao={a} ativo={ativo} aoCancelar={() => setConfirmando(false)}
                  aoConfirmar={g => {
                    setConfirmando(false)
                    setResultado({ tipo: 'success', texto: `Grau de dependência confirmado: ${g.classificacao}.${ativo ? ` O anterior (${ativo.classificacao}) foi substituído e continua no histórico.` : ''}` })
                    carregarGraus()
                  }}
                  aoFalhar={texto => setResultado({ tipo: 'error', texto })} />
              )}
            </section>
          )}
          <Link to={`/residentes/${a.residente_id}`} className="inline-flex min-h-[32px] items-center text-sm font-medium text-primary hover:underline">Abrir prontuário de {nome}</Link>
        </div>
      </DialogContent>
    </Dialog>
  )
}

function ConfirmarGrau({ avaliacao: a, ativo, aoCancelar, aoConfirmar, aoFalhar }: {
  avaliacao: Avaliacao; ativo: GrauDependencia | null; aoCancelar: () => void
  aoConfirmar: (g: GrauDependencia) => void; aoFalhar: (texto: string) => void
}) {
  // E1.8 (#374): a Katz calculada sugere o grau (backend). Sem cálculo, só
  // pré-seleciona quando a classificação já é um grau oficial. A decisão é de quem confirma.
  const sugerido: Grau | '' = a.grau_sugerido
    ?? ((GRAUS as readonly string[]).includes(a.classificacao || '') ? (a.classificacao as Grau) : '')
  const [classificacao, setClassificacao] = useState<Grau | ''>(sugerido)
  const [ciente, setCiente] = useState(false)
  const divergente = !!a.grau_sugerido && !!classificacao && classificacao !== a.grau_sugerido
  const [justificativa, setJustificativa] = useState('')
  const [validade, setValidade] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function confirmar(e: React.FormEvent) {
    e.preventDefault()
    if (!classificacao) return
    setSalvando(true)
    try {
      aoConfirmar(await grausApi.confirmarPorAvaliacao({
        residente_id: a.residente_id, avaliacao_id: a.id, classificacao, justificativa: justificativa.trim(),
        ...(validade ? { validade } : {}),
        ...(divergente ? { ciente_divergencia: true } : {}),
      }))
    } catch (err) {
      aoFalhar(mensagemDeErro(err, 'Não foi possível confirmar o grau.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <form onSubmit={confirmar} className="space-y-3 border-t border-border pt-3">
      {a.grau_sugerido ? (
        <p className="text-sm text-foreground">
          Grau sugerido pela Katz: <strong>{a.grau_sugerido}</strong>
          {a.avd_dependentes != null && ` (${a.avd_dependentes} ${a.avd_dependentes === 1 ? 'atividade' : 'atividades'} com dependência)`}. A confirmação é sua.
        </p>
      ) : a.classificacao && <p className="text-xs text-muted-foreground">Classificação registrada na avaliação: <strong>{a.classificacao}</strong> (sugestão; a confirmação é sua).</p>}
      {ativo && <Alert variant="warning">Ao confirmar, o grau atual ({ativo.classificacao}) passa a “substituído” e fica no histórico.</Alert>}
      <div className="space-y-2">
        <Label htmlFor="cg-classificacao">Grau confirmado</Label>
        <select id="cg-classificacao" required className={SELECT} value={classificacao} onChange={e => setClassificacao(e.target.value as Grau)}>
          <option value="">Selecione…</option>
          {GRAUS.map(g => <option key={g} value={g}>{g}</option>)}
        </select>
      </div>
      {divergente && (
        <Alert variant="warning">
          {classificacao} é diferente do grau sugerido pela Katz ({a.grau_sugerido}). Explique o motivo na justificativa.
          <label className="mt-2 flex min-h-[44px] items-center gap-3 font-medium">
            <input type="checkbox" className="size-5" checked={ciente} onChange={e => setCiente(e.target.checked)} />
            Confirmo {classificacao} mesmo assim
          </label>
        </Alert>
      )}
      <div className="space-y-2">
        <Label htmlFor="cg-justificativa">Justificativa</Label>
        <textarea id="cg-justificativa" required rows={2} className={AREA} value={justificativa} onChange={e => setJustificativa(e.target.value)} />
      </div>
      <div className="space-y-2">
        <Label htmlFor="cg-validade">Válido até (opcional)</Label>
        <Input id="cg-validade" type="date" value={validade} onChange={e => setValidade(e.target.value)} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!classificacao || !justificativa.trim() || (divergente && !ciente) || salvando}>
          {salvando && <Loader2 className="animate-spin" aria-hidden="true" />} Confirmar grau
        </Button>
        <Button type="button" variant="ghost" onClick={aoCancelar}>Cancelar</Button>
      </div>
    </form>
  )
}
