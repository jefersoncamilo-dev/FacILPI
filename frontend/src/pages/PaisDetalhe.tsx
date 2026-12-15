import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { ArrowLeft, Check, CheckCircle2, CircleDot, Clock, Copy, Loader2, Plus, Trash2, XCircle } from 'lucide-react'
import { api, formatDate, formatDateTime, mensagemDeErro } from '../services/api'
import {
  CICLO, EDITAVEL, FREQUENCIAS_PAIS, NIVEIS_PAIS, paisApi, PERFIS_RESPONSAVEIS_PAIS, PROXIMA_ACAO, REFEICOES_PAIS,
  rotuloFrequencia, rotuloNivel, rotuloPerfilResponsavel, rotuloRefeicao, ROTULO_PAIS, TERMINAIS_PAIS,
  type Intervencao, type Plano, type TipoItem,
} from '../services/pais'
import { cuidadosApi, horariosDoTexto, prioridadeDoTexto, timezoneLocal, type Prioridade, type Programacao, type ProgramacaoNova } from '../services/cuidados'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { variantePais } from './Pais'
import { Button } from '../components/ui/button'
import { Input, Label } from '../components/ui/input'
import { Alert, Badge, Skeleton } from '../components/ui/feedback'
import { Dialog, DialogContent } from '../components/ui/dialog'
import { AcessoNegado, ErrorState } from '../components/ui/states'
import { cn } from '../lib/utils'
import { hojeLocal, instanteLocal } from '../lib/tempo'
import { AvisoHorariosPassados } from '../components/plantao/AvisoHorariosPassados'

type Funcionario = { id: string; nome: string; situacao: string; cargo?: string | null }
const SELECT = 'flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'
const AREA = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

const SECOES: { tipo: TipoItem; titulo: string; singular: string }[] = [
  { tipo: 'necessidades', titulo: 'Necessidades', singular: 'necessidade' },
  { tipo: 'metas', titulo: 'Metas', singular: 'meta' },
  { tipo: 'intervencoes', titulo: 'Intervenções', singular: 'intervenção' },
]

/** Detalhe do PAIS (UX-07 / #80): ciclo, próxima ação e conteúdo do plano. */
export function PaisDetalhe() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const { pode } = usePermissoesOuPadrao()
  const [plano, setPlano] = useState<Plano | null>(null)
  const [falha, setFalha] = useState<'nao_encontrado' | 'negado' | 'erro' | null>(null)
  const [nome, setNome] = useState<string | null>(null)
  const [equipe, setEquipe] = useState<Funcionario[] | null>(null)
  const [aviso, setAviso] = useState<{ tipo: 'success' | 'error'; texto: string } | null>(null)
  const [executando, setExecutando] = useState(false)
  const [dialogo, setDialogo] = useState<'encerrar' | 'versao' | TipoItem | null>(null)
  const [anterior, setAnterior] = useState<Plano | null>(null)
  const [programar, setProgramar] = useState<Intervencao | null>(null)
  // E3.5: programações ativas deste PAIS, para marcar a intervenção e não duplicar horário.
  const [programadas, setProgramadas] = useState<Programacao[]>([])

  // E3.1 (D71): só vale a resposta da versão aberta agora; outra que chegue
  // atrasada (rede lenta) não mostra a v1 no endereço da v2.
  const seq = useRef(0)
  const carregar = useCallback(async () => {
    const meu = ++seq.current
    try {
      const p = await paisApi.obter(id)
      if (meu !== seq.current) return
      setPlano(p)
      setFalha(null)
      api.get<{ nome: string }>(`/residentes/${p.residente_id}`).then(r => setNome(r.data?.nome || null)).catch(() => setNome(null))
      if (p.anterior_id) paisApi.obter(p.anterior_id).then(setAnterior).catch(() => setAnterior(null))
      else setAnterior(null)
    } catch (e: any) {
      if (meu !== seq.current) return
      const st = e?.response?.status
      setFalha(st === 404 ? 'nao_encontrado' : st === 403 ? 'negado' : 'erro')
    }
  }, [id])

  const podeVerProgramacao = pode('programacoes:ler')
  const vigenteId = plano?.situacao === 'vigente' ? plano.id : null
  const carregarProgramadas = useCallback(() => {
    if (!vigenteId || !podeVerProgramacao) { setProgramadas([]); return }
    cuidadosApi.doPlano(vigenteId).then(l => setProgramadas((l || []).filter(x => x.situacao === 'ativa'))).catch(() => setProgramadas([]))
  }, [vigenteId, podeVerProgramacao])
  useEffect(() => { carregarProgramadas() }, [carregarProgramadas])
  const horariosProgramados = (intervencaoId: string) =>
    [...new Set(programadas.filter(x => x.intervencao_id === intervencaoId).flatMap(x => x.horarios))].sort()

  // Outra versão (ou outro plano): carregando, sem o conteúdo da anterior.
  useEffect(() => { setPlano(null); setAnterior(null); setFalha(null); carregar() }, [carregar])
  useEffect(() => {
    // Revisor, aprovador e responsável são designados entre os funcionários
    // ativos (contrato do backend). Sem acesso à equipe, as ações que exigem
    // designação explicam o bloqueio em vez de pedir um id.
    api.get<Funcionario[]>('/funcionarios/').then(r => setEquipe((r.data || []).filter(f => f.situacao === 'ativo'))).catch(() => setEquipe(null))
  }, [])

  async function executar(fn: () => Promise<unknown>, sucesso: string, depois?: (r: any) => void) {
    setExecutando(true)
    setAviso(null)
    try {
      const r = await fn()
      if (depois) depois(r)
      else await carregar()
      setAviso({ tipo: 'success', texto: sucesso })
    } catch (e) {
      await carregar()
      setAviso({ tipo: 'error', texto: mensagemDeErro(e, 'Não foi possível concluir a ação.') })
    } finally {
      setExecutando(false)
      setDialogo(null)
    }
  }

  if (falha === 'nao_encontrado') return <ErrorState title="Plano não encontrado" description={<>Ele pode pertencer a outra instituição. <Link to="/plano" className="font-semibold text-primary underline">Voltar aos planos</Link></>} />
  // E3.3: 403 é negativa, não "avise o administrador".
  if (falha === 'negado') return <AcessoNegado oque="o Plano de Cuidados (PAIS)" />
  if (falha === 'erro') return <ErrorState title="Não foi possível carregar o plano" onRetry={carregar} />
  if (!plano) return <div className="space-y-4" aria-label="Carregando plano"><Skeleton className="h-10 w-72" /><Skeleton className="h-24 w-full" /><Skeleton className="h-64 w-full" /></div>

  const p = plano
  const editavel = EDITAVEL.includes(p.situacao) && pode('planos_cuidados:atualizar')
  const proxima = PROXIMA_ACAO[p.situacao]
  const ativos = {
    necessidades: p.necessidades.filter(n => n.situacao === 'ativa'),
    metas: p.metas.filter(m => m.situacao === 'ativa'),
    intervencoes: p.intervencoes.filter(i => i.situacao === 'ativa'),
  }
  const completo = ativos.necessidades.length > 0 && ativos.metas.length > 0 && ativos.intervencoes.length > 0
  const bloqueadoPorVigente = p.situacao === 'aprovado' && anterior?.situacao === 'vigente'
  const nomeFuncionario = (fid: string | null) => (fid && equipe?.find(f => f.id === fid)?.nome) || null

  async function avancar() {
    if (!proxima) return
    const fns = {
      iniciar: () => paisApi.iniciarElaboracao(p.id),
      revisar: () => paisApi.revisar(p.id),
      aprovar: () => paisApi.aprovar(p.id),
      ativar: () => paisApi.ativar(p.id),
    }
    await executar(fns[proxima.acao], proxima.sucesso)
  }

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <Link to="/plano" className="inline-flex min-h-[32px] items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-4" aria-hidden="true" /> Plano de cuidados
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h1 className="font-display text-titulo-tela text-brand-ink">{nome || 'Residente'}</h1>
            <p className="text-sm text-muted-foreground">
              PAIS versão {p.versao} · desde {formatDate(p.data_inicial)}{p.data_final ? ` até ${formatDate(p.data_final)}` : ''}
              {' · '}<Link to={`/residentes/${p.residente_id}`} className="font-medium text-primary hover:underline">prontuário</Link>
            </p>
          </div>
          <Badge variant={variantePais(p.situacao)} className="text-sm">{ROTULO_PAIS[p.situacao]}</Badge>
        </div>
        {p.objetivos && <p className="rounded-lg bg-muted px-4 py-3 text-sm text-foreground"><strong className="font-semibold">Objetivos:</strong> {p.objetivos}</p>}
        {p.motivo_versao && <p className="text-xs text-muted-foreground">Motivo desta versão: {p.motivo_versao}</p>}
      </div>

      <nav aria-label="Ciclo do plano">
        <ol className="grid grid-cols-5 gap-2">
          {CICLO.map((etapa, i) => {
            const atual = CICLO.indexOf(p.situacao)
            const feito = TERMINAIS_PAIS.includes(p.situacao) || (atual >= 0 && i < atual)
            const corrente = etapa === p.situacao
            return (
              <li key={etapa} aria-current={corrente ? 'step' : undefined} className="flex flex-col items-center gap-1.5 text-center">
                <span className={cn('flex size-8 items-center justify-center rounded-full border-2 text-xs font-semibold',
                  feito && 'border-primary bg-primary text-primary-foreground', corrente && !feito && 'border-brand bg-brand-soft text-primary ring-4 ring-brand/15',
                  !feito && !corrente && 'border-border bg-card text-muted-foreground')}>
                  {feito ? <Check className="size-4" aria-hidden="true" /> : i + 1}
                </span>
                <span className={cn('text-[11px] leading-tight', corrente ? 'font-semibold text-foreground' : 'text-muted-foreground')}>{ROTULO_PAIS[etapa]}</span>
              </li>
            )
          })}
        </ol>
      </nav>

      {aviso && <Alert variant={aviso.tipo}>{aviso.texto}</Alert>}

      {TERMINAIS_PAIS.includes(p.situacao) && (
        <Alert variant="info" title={p.situacao === 'encerrado' ? `Plano encerrado em ${formatDate(p.encerrado_em)}` : 'Versão substituída'}>
          {p.situacao === 'encerrado' ? `Motivo: ${p.motivo_encerramento}` : p.superseded_by ? <Link to={`/plano/${p.superseded_by}`} className="font-semibold underline">Abrir a versão que a substituiu</Link> : null}
        </Alert>
      )}

      {proxima && pode(proxima.permissao) && (
        <section aria-label="Próxima etapa" className="glass space-y-3 rounded-card p-5">
          <h2 className="font-display text-titulo-secao text-brand-ink">Próxima etapa: {proxima.rotulo}</h2>
          {proxima.acao === 'aprovar' && (
            <ul className="space-y-1 text-sm">
              {SECOES.map(s => {
                const ok = ativos[s.tipo].length > 0
                return (
                  <li key={s.tipo} className={cn('flex items-center gap-2', ok ? 'text-primary' : 'text-alerta-forte')}>
                    {ok ? <CheckCircle2 className="size-4" aria-hidden="true" /> : <CircleDot className="size-4" aria-hidden="true" />}
                    Ao menos uma {s.singular} ativa{ok ? '' : ' — pendente'}
                  </li>
                )
              })}
            </ul>
          )}
          {(proxima.acao === 'revisar' || proxima.acao === 'aprovar') && (
            // E2.3 (#381, P14): sem escolha de nome; fica registrado quem está logado.
            <p className="text-sm text-muted-foreground">
              A {proxima.acao === 'revisar' ? 'revisão' : 'aprovação'} fica registrada em seu nome.
              {proxima.acao === 'aprovar' && ' Quem elaborou ou revisou o plano não pode aprová-lo.'}
            </p>
          )}
          {bloqueadoPorVigente && anterior && (
            <Alert variant="warning" title="A versão anterior ainda está vigente">
              Para esta versão entrar em vigência, encerre antes a <Link to={`/plano/${anterior.id}`} className="font-semibold underline">versão {anterior.versao}</Link>.
            </Alert>
          )}
          <Button disabled={executando || (proxima.acao === 'aprovar' && !completo) || bloqueadoPorVigente} onClick={avancar}>
            {executando && <Loader2 className="animate-spin" aria-hidden="true" />} {proxima.rotulo}
          </Button>
        </section>
      )}

      {(p.revisado_em || p.aprovado_em) && (
        <p className="text-xs text-muted-foreground">
          {p.revisado_em && <>Revisado em {formatDateTime(p.revisado_em)}{p.revisor_nome ? ` por ${p.revisor_nome}` : ''}. </>}
          {p.aprovado_em && <>Aprovado em {formatDateTime(p.aprovado_em)}{p.aprovador_nome ? ` por ${p.aprovador_nome}` : ''}.</>}
        </p>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {SECOES.map(s => (
          <section key={s.tipo} aria-label={s.titulo} className="glass space-y-3 rounded-card p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-titulo-secao text-brand-ink">{s.titulo} <span className="text-sm font-normal text-muted-foreground">({ativos[s.tipo].length})</span></h2>
              {editavel && (
                <Button variant="outline" size="sm" className="h-9" onClick={() => setDialogo(s.tipo)}>
                  <Plus aria-hidden="true" /> Adicionar
                </Button>
              )}
            </div>
            {ativos[s.tipo].length === 0 ? (
              <p className="text-sm text-muted-foreground">Nenhuma {s.singular} ativa.</p>
            ) : (
              <ul className="space-y-2">
                {(ativos[s.tipo] as { id: string; descricao: string }[]).map(item => (
                  <li key={item.id} className="flex items-start gap-2 rounded-lg bg-muted/60 px-3 py-2 text-sm">
                    <div className="min-w-0 flex-1">
                      <p className="text-foreground">{item.descricao}</p>
                      <DetalheItem tipo={s.tipo} item={item} plano={p} nomeFuncionario={nomeFuncionario} />
                      {s.tipo === 'intervencoes' && horariosProgramados(item.id).length > 0 && (
                        <p className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-primary">
                          <Clock className="size-3.5" aria-hidden="true" /> Programado: {horariosProgramados(item.id).join(', ')}
                        </p>
                      )}
                    </div>
                    {s.tipo === 'intervencoes' && p.situacao === 'vigente' && pode('programacoes:criar') && (
                      <Button variant="outline" size="sm" className="h-9 shrink-0" disabled={executando}
                        aria-label={`Programar horários: ${item.descricao}`} onClick={() => setProgramar(item as Intervencao)}>
                        <Clock aria-hidden="true" /> Programar horários
                      </Button>
                    )}
                    {editavel && (
                      <button type="button" aria-label={`Remover ${s.singular}: ${item.descricao}`} disabled={executando}
                        onClick={() => executar(() => paisApi.inativar(p.id, s.tipo, item.id), `${s.singular[0].toUpperCase()}${s.singular.slice(1)} removida do plano.`)}
                        className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-critico-soft hover:text-critico-texto">
                        <Trash2 className="size-4" aria-hidden="true" />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </div>
      {!EDITAVEL.includes(p.situacao) && !TERMINAIS_PAIS.includes(p.situacao) && (
        <p className="text-sm text-muted-foreground">O conteúdo fica fixo depois da elaboração. Ajustes são feitos em uma nova versão, a partir do plano aprovado ou vigente.</p>
      )}

      {(p.situacao === 'aprovado' || p.situacao === 'vigente') && (pode('planos_cuidados:atualizar') || (p.situacao === 'vigente' && pode('planos_cuidados:encerrar'))) && (
        <section aria-label="Outras ações" className="flex flex-wrap gap-2">
          {pode('planos_cuidados:atualizar') && !p.superseded_by && (
            <Button variant="outline" onClick={() => setDialogo('versao')}><Copy aria-hidden="true" /> Criar nova versão</Button>
          )}
          {p.situacao === 'vigente' && pode('planos_cuidados:encerrar') && (
            <Button variant="ghost" className="text-critico-texto hover:bg-critico-soft" onClick={() => setDialogo('encerrar')}><XCircle aria-hidden="true" /> Encerrar plano</Button>
          )}
        </section>
      )}
      {p.anterior_id && <p className="text-xs text-muted-foreground"><Link to={`/plano/${p.anterior_id}`} className="inline-flex min-h-[32px] items-center font-medium text-primary hover:underline">Ver versão anterior</Link></p>}

      {(dialogo === 'necessidades' || dialogo === 'metas' || dialogo === 'intervencoes') && (
        <DialogoItem tipo={dialogo} plano={p} equipe={equipe} aoFechar={() => setDialogo(null)}
          aoSalvar={dados => executar(() => paisApi.adicionar(p.id, dialogo, dados), 'Item adicionado ao plano.')} />
      )}
      {programar && (
        <DialogoProgramar plano={p} intervencao={programar} jaProgramados={horariosProgramados(programar.id)} aoFechar={() => setProgramar(null)}
          aoSalvar={dados => executar(() => cuidadosApi.criar(dados),
            'Horários programados. Os cuidados aparecem no Meu Plantão de quem estiver no turno.', () => { setProgramar(null); carregarProgramadas() })} />
      )}
      {dialogo === 'versao' && (
        <DialogoTexto titulo="Criar nova versão" descricao={p.situacao === 'vigente'
            ? 'A nova versão nasce como rascunho, com as necessidades, metas e intervenções ativas desta. Esta continua vigente enquanto a nova é elaborada; para a nova entrar em vigência, esta precisa ser encerrada.'
            : 'A nova versão nasce como rascunho, com as necessidades, metas e intervenções ativas desta. Ao entrar em vigência, ela substitui esta.'}
          rotulo="Motivo da nova versão" botao="Criar nova versão" aoFechar={() => setDialogo(null)}
          aoConfirmar={motivo => executar(() => paisApi.novaVersao(p.id, motivo), 'Nova versão criada.', (nova: Plano) => navigate(`/plano/${nova.id}`))} />
      )}
      {dialogo === 'encerrar' && (
        <DialogoTexto titulo="Encerrar plano" descricao="O plano deixa de valer. Todo o conteúdo e o histórico são preservados." rotulo="Motivo do encerramento"
          botao="Encerrar plano" destrutiva equipe={equipe} aoFechar={() => setDialogo(null)}
          aoConfirmar={(motivo, fid) => executar(() => paisApi.encerrar(p.id, motivo, fid as string), 'Plano encerrado.')} />
      )}
    </div>
  )
}

function DetalheItem({ tipo, item, plano, nomeFuncionario }: { tipo: TipoItem; item: any; plano: Plano; nomeFuncionario: (id: string | null) => string | null }) {
  const partes: string[] = []
  const necessidade = item.necessidade_id ? plano.necessidades.find(n => n.id === item.necessidade_id) : undefined
  if (tipo === 'necessidades') partes.push(...[item.categoria, item.gravidade && `gravidade ${rotuloNivel(item.gravidade)}`, item.origem !== 'manual' && `origem: ${item.origem}`].filter(Boolean))
  if (tipo === 'metas') partes.push(...[item.indicador && `indicador: ${item.indicador}`, item.valor_esperado && `esperado: ${item.valor_esperado}`, item.prazo && `prazo ${formatDate(item.prazo)}`, item.responsavel_nome ?? nomeFuncionario(item.responsavel_funcionario_id), necessidade && `para: ${necessidade.descricao}`].filter(Boolean))
  if (tipo === 'intervencoes') {
    partes.push(...[rotuloFrequencia(item.frequencia), item.horario, rotuloPerfilResponsavel(item.perfil_responsavel), item.refeicao && `refeição: ${rotuloRefeicao(item.refeicao)}`, item.prioridade && `prioridade ${rotuloNivel(item.prioridade)}`, necessidade && `para: ${necessidade.descricao}`].filter(Boolean))
  }
  return partes.length ? <p className="text-xs text-muted-foreground">{partes.join(' · ')}</p> : null
}

/** E3.6 (D42): gravidade e prioridade escolhidas da lista, não digitadas. */
function SelectNivel({ id, value, onChange }: { id: string; value: string; onChange: (e: { target: { value: string } }) => void }) {
  return (
    <select id={id} className={SELECT} value={value} onChange={onChange}>
      <option value="">Não informada</option>
      {NIVEIS_PAIS.map(n => <option key={n.valor} value={n.valor}>{n.rotulo}</option>)}
    </select>
  )
}

/** #417 (P18): frequência, perfil responsável e refeição escolhidos da lista. */
function SelectLista({ id, vazio, opcoes, value, onChange }: {
  id: string; vazio: string; opcoes: readonly { valor: string; rotulo: string }[]; value: string; onChange: (e: { target: { value: string } }) => void
}) {
  return (
    <select id={id} className={SELECT} value={value} onChange={onChange}>
      <option value="">{vazio}</option>
      {opcoes.map(o => <option key={o.valor} value={o.valor}>{o.rotulo}</option>)}
    </select>
  )
}

function DialogoItem({ tipo, plano, equipe, aoFechar, aoSalvar }: {
  tipo: TipoItem; plano: Plano; equipe: Funcionario[] | null; aoFechar: () => void; aoSalvar: (dados: Record<string, string>) => void
}) {
  const [dados, setDados] = useState<Record<string, string>>({})
  const campo = (chave: string) => ({ value: dados[chave] || '', onChange: (e: { target: { value: string } }) => setDados({ ...dados, [chave]: e.target.value }) })
  const titulo = { necessidades: 'Nova necessidade', metas: 'Nova meta', intervencoes: 'Nova intervenção' }[tipo]
  function salvar(e: React.FormEvent) {
    e.preventDefault()
    const limpos = Object.fromEntries(Object.entries(dados).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v))
    aoSalvar(limpos)
  }
  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title={titulo}>
        <form onSubmit={salvar} className="space-y-4">
          <div className="space-y-2"><Label htmlFor="item-descricao">Descrição</Label><textarea id="item-descricao" required rows={2} className={AREA} {...campo('descricao')} /></div>
          {tipo === 'necessidades' && (
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-2"><Label htmlFor="item-categoria">Categoria</Label><Input id="item-categoria" {...campo('categoria')} /></div>
              <div className="space-y-2"><Label htmlFor="item-gravidade">Gravidade</Label><SelectNivel id="item-gravidade" {...campo('gravidade')} /></div>
            </div>
          )}
          {tipo === 'metas' && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-2"><Label htmlFor="item-indicador">Indicador</Label><Input id="item-indicador" {...campo('indicador')} /></div>
                <div className="space-y-2"><Label htmlFor="item-esperado">Valor esperado</Label><Input id="item-esperado" {...campo('valor_esperado')} /></div>
              </div>
              <div className="space-y-2"><Label htmlFor="item-prazo">Prazo</Label><Input id="item-prazo" type="date" {...campo('prazo')} /></div>
              {plano.necessidades.some(n => n.situacao === 'ativa') && (
                <div className="space-y-2">
                  <Label htmlFor="item-meta-necessidade">Atende à necessidade (opcional)</Label>
                  <select id="item-meta-necessidade" className={SELECT} {...campo('necessidade_id')}>
                    <option value="">Nenhuma específica</option>
                    {plano.necessidades.filter(n => n.situacao === 'ativa').map(n => <option key={n.id} value={n.id}>{n.descricao}</option>)}
                  </select>
                </div>
              )}
              {equipe && (
                <div className="space-y-2">
                  <Label htmlFor="item-responsavel">Responsável (opcional)</Label>
                  <select id="item-responsavel" className={SELECT} {...campo('responsavel_funcionario_id')}>
                    <option value="">Sem responsável definido</option>
                    {equipe.map(f => <option key={f.id} value={f.id}>{f.nome}</option>)}
                  </select>
                </div>
              )}
            </>
          )}
          {tipo === 'intervencoes' && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-2">
                  <Label htmlFor="item-frequencia">Frequência</Label>
                  <SelectLista id="item-frequencia" vazio="Não informada" opcoes={FREQUENCIAS_PAIS} {...campo('frequencia')} />
                </div>
                <div className="space-y-2"><Label htmlFor="item-horario">Horário</Label><Input id="item-horario" maxLength={20} {...campo('horario')} /></div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-2">
                  <Label htmlFor="item-perfil">Perfil responsável</Label>
                  <SelectLista id="item-perfil" vazio="Não informado" opcoes={PERFIS_RESPONSAVEIS_PAIS} {...campo('perfil_responsavel')} />
                </div>
                <div className="space-y-2"><Label htmlFor="item-prioridade">Prioridade</Label><SelectNivel id="item-prioridade" {...campo('prioridade')} /></div>
              </div>
              {plano.necessidades.some(n => n.situacao === 'ativa') && (
                <div className="space-y-2">
                  <Label htmlFor="item-necessidade">Atende à necessidade (opcional)</Label>
                  <select id="item-necessidade" className={SELECT} {...campo('necessidade_id')}>
                    <option value="">Nenhuma específica</option>
                    {plano.necessidades.filter(n => n.situacao === 'ativa').map(n => <option key={n.id} value={n.id}>{n.descricao}</option>)}
                  </select>
                </div>
              )}
              <div className="space-y-2">
                <Label htmlFor="item-refeicao">É refeição?</Label>
                <SelectLista id="item-refeicao" vazio="Não é refeição" opcoes={REFEICOES_PAIS} {...campo('refeicao')} />
                <p className="text-xs text-muted-foreground">Na refeição, quem registra o cuidado informa quanto o residente comeu.</p>
              </div>
              <div className="space-y-2"><Label htmlFor="item-instrucoes">Instruções (opcional)</Label><textarea id="item-instrucoes" rows={2} className={AREA} {...campo('instrucoes')} /></div>
            </>
          )}
          <Button type="submit" className="w-full" disabled={!dados.descricao?.trim()}>Adicionar</Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function DialogoTexto({ titulo, descricao, rotulo, botao, destrutiva, equipe, aoFechar, aoConfirmar }: {
  titulo: string; descricao: string; rotulo: string; botao: string; destrutiva?: boolean; equipe?: Funcionario[] | null
  aoFechar: () => void; aoConfirmar: (texto: string, funcionarioId?: string) => void
}) {
  const [texto, setTexto] = useState('')
  const [fid, setFid] = useState('')
  const exigeFuncionario = equipe !== undefined
  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title={titulo} description={descricao}>
        <form onSubmit={e => { e.preventDefault(); aoConfirmar(texto.trim(), fid || undefined) }} className="space-y-4">
          {exigeFuncionario && (equipe === null ? (
            <Alert variant="warning">Seu perfil não consegue listar a equipe para designar o responsável.</Alert>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="dt-funcionario">Responsável</Label>
              <select id="dt-funcionario" required className={SELECT} value={fid} onChange={e => setFid(e.target.value)}>
                <option value="">Selecione um funcionário ativo…</option>
                {equipe!.map(f => <option key={f.id} value={f.id}>{f.nome}</option>)}
              </select>
            </div>
          ))}
          <div className="space-y-2"><Label htmlFor="dt-texto">{rotulo}</Label><textarea id="dt-texto" required rows={3} className={AREA} value={texto} onChange={e => setTexto(e.target.value)} /></div>
          <Button type="submit" variant={destrutiva ? 'destructive' : 'default'} className="w-full" disabled={!texto.trim() || (exigeFuncionario && !fid)}>{botao}</Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

// E1.1 (#371): dias e horas no fuso da ILPI, não no do navegador.
const hojeISO = () => hojeLocal()
// Início hoje vale a partir de agora (não cria cuidados já atrasados); em outra data, desde 00:00 local da ILPI.
function inicioDe(data: string) {
  return data === hojeISO() ? new Date().toISOString() : (instanteLocal(data, '00:00') ?? new Date()).toISOString()
}

/** Programar horários de uma intervenção do PAIS vigente (M12 / #185). Programação não é execução. */
function DialogoProgramar({ plano, intervencao, jaProgramados, aoFechar, aoSalvar }: {
  plano: Plano; intervencao: Intervencao; jaProgramados: string[]; aoFechar: () => void; aoSalvar: (dados: ProgramacaoNova) => void
}) {
  // E3.5: vem com o que a intervenção já diz (horário e prioridade), menos o que já está programado.
  const [horarios, setHorarios] = useState<string[]>(() => {
    const sugeridos = horariosDoTexto(intervencao.horario).filter(h => !jaProgramados.includes(h))
    return sugeridos.length ? sugeridos : ['']
  })
  const inicioMinimo = plano.data_inicial > hojeISO() ? plano.data_inicial : hojeISO()
  const [inicio, setInicio] = useState(inicioMinimo)
  const [fim, setFim] = useState('')
  // #417: área responsável só da equipe técnica; texto antigo da intervenção não vem preenchido.
  const [perfil, setPerfil] = useState(() => PERFIS_RESPONSAVEIS_PAIS.some(p => p.valor === intervencao.perfil_responsavel) ? intervencao.perfil_responsavel! : '')
  const [prioridade, setPrioridade] = useState<Prioridade>(() => prioridadeDoTexto(intervencao.prioridade) ?? 'media')
  const validos = horarios.filter(h => h)
  const repetido = new Set(validos).size !== validos.length
  const jaExistem = validos.filter(h => jaProgramados.includes(h))
  function salvar(e: React.FormEvent) {
    e.preventDefault()
    aoSalvar({
      plano_id: plano.id, intervencao_id: intervencao.id, horarios: [...validos].sort(), timezone: timezoneLocal(),
      vigencia_inicio: inicioDe(inicio), ...(fim ? { vigencia_fim: (instanteLocal(fim, '23:59:59') ?? new Date(`${fim}T23:59:59`)).toISOString() } : {}),
      ...(perfil ? { perfil_responsavel: perfil } : {}), prioridade,
    })
  }
  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title="Programar horários" description={`${intervencao.descricao}. A programação gera os cuidados previstos no Meu Plantão; a execução continua sendo registrada por quem cuida.`}>
        <form onSubmit={salvar} className="space-y-4">
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">Horários do dia</legend>
            {(intervencao.frequencia || jaProgramados.length > 0) && (
              <p className="text-xs text-muted-foreground">
                {intervencao.frequencia ? `No plano: ${rotuloFrequencia(intervencao.frequencia)}. ` : ''}
                {jaProgramados.length > 0 ? `Já programado: ${jaProgramados.join(', ')}.` : ''}
              </p>
            )}
            {horarios.map((h, i) => (
              <div key={i} className="flex gap-2">
                <Input type="time" aria-label={`Horário ${i + 1}`} value={h} required={i === 0}
                  onChange={e => setHorarios(horarios.map((x, j) => (j === i ? e.target.value : x)))} />
                {horarios.length > 1 && (
                  <button type="button" aria-label={`Remover horário ${i + 1}`} onClick={() => setHorarios(horarios.filter((_, j) => j !== i))}
                    className="inline-flex size-12 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-critico-soft hover:text-critico-texto">
                    <Trash2 className="size-4" aria-hidden="true" />
                  </button>
                )}
              </div>
            ))}
            {horarios.length < 48 && (
              <Button type="button" variant="outline" size="sm" className="h-9" onClick={() => setHorarios([...horarios, ''])}><Plus aria-hidden="true" /> Outro horário</Button>
            )}
            {repetido && <p className="text-sm text-critico-texto">Há horários repetidos.</p>}
            {jaExistem.length > 0 && (
              <p className="text-sm text-critico-texto">Já programado às {jaExistem.join(', ')}. Escolha outro horário.</p>
            )}
            {inicio === hojeISO() && <AvisoHorariosPassados horarios={validos} oQue="O cuidado" />}
          </fieldset>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2"><Label htmlFor="prog-inicio">A partir de</Label><Input id="prog-inicio" type="date" required min={inicioMinimo} max={plano.data_final || undefined} value={inicio} onChange={e => setInicio(e.target.value)} /></div>
            <div className="space-y-2"><Label htmlFor="prog-fim">Até (opcional)</Label><Input id="prog-fim" type="date" min={inicio} max={plano.data_final || undefined} value={fim} onChange={e => setFim(e.target.value)} /></div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label htmlFor="prog-perfil">Área responsável</Label>
              <SelectLista id="prog-perfil" vazio="Não informada" opcoes={PERFIS_RESPONSAVEIS_PAIS} value={perfil} onChange={e => setPerfil(e.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="prog-prioridade">Prioridade</Label>
              <select id="prog-prioridade" className={SELECT} value={prioridade} onChange={e => setPrioridade(e.target.value as Prioridade)}>
                <option value="baixa">Baixa</option><option value="media">Média</option><option value="alta">Alta</option>
              </select>
            </div>
          </div>
          <Button type="submit" className="w-full" disabled={!validos.length || repetido || jaExistem.length > 0 || !inicio}>Programar</Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
