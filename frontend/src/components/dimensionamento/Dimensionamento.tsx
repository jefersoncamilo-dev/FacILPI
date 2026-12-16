import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { History, Plus, RefreshCw, Scale, Trash2, Users } from 'lucide-react'
import { formatDateTime, mensagemDeErro } from '../../services/api'
import { escalaApi, type Turno } from '../../services/escala'
import {
  CATEGORIAS, CATEGORIAS_DO_REQUISITO, dimensionamentoApi, GRAUS, ROTULO_CATEGORIA,
  type CategoriaAssistencial, type CategoriaDoRequisito, type CategoriaFuncionario, type Dimensionamento as DadosDoDia,
  type ItemDimensionamento, type Regra, type Requisito,
} from '../../services/dimensionamento'
import { Button } from '../ui/button'
import { Alert, Badge, Skeleton } from '../ui/feedback'
import { EmptyState, ErrorState } from '../ui/states'

const CAMPO = 'block min-h-[44px] w-full rounded-md border border-border bg-card px-3 text-sm'

type Carga<T> = { status: 'carregando' } | { status: 'ok'; dados: T } | { status: 'erro'; mensagem: string }

function hora(iso: string, fuso: string) {
  return new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', timeZone: fuso })
}

function plural(n: number, um: string, varios: string) {
  return `${n} ${n === 1 ? um : varios}`
}

/**
 * Dimensionamento (#363): necessário × escalado por turno, pela regra da ILPI.
 * Avisa; não bloqueia a escala. A regra é gravada pelo RT e os valores devem
 * ser conferidos contra o texto vigente da RDC 502 — nada vem pré-preenchido.
 */
export function Dimensionamento({ gerenciar, podeVerCategorias, podeEditarCategorias }: {
  gerenciar: boolean
  podeVerCategorias: boolean
  podeEditarCategorias: boolean
}) {
  const [dia, setDia] = useState<string | null>(null)
  const [carga, setCarga] = useState<Carga<DadosDoDia>>({ status: 'carregando' })
  const [regras, setRegras] = useState<Regra[]>([])
  const [editando, setEditando] = useState(false)

  const recarregar = useCallback(async () => {
    try {
      const [dados, versoes] = await Promise.all([dimensionamentoApi.doDia(dia ?? undefined), dimensionamentoApi.regras()])
      setCarga({ status: 'ok', dados })
      setRegras(versoes)
    } catch (e) {
      setCarga({ status: 'erro', mensagem: mensagemDeErro(e, 'Não foi possível carregar o dimensionamento.') })
    }
  }, [dia])
  useEffect(() => { void recarregar() }, [recarregar])

  if (carga.status === 'carregando') {
    return <div className="space-y-3" aria-label="Carregando">{[0, 1].map(i => <Skeleton key={i} className="h-20 w-full" />)}</div>
  }
  if (carga.status === 'erro') {
    return <ErrorState title="Não foi possível carregar o dimensionamento" description={carga.mensagem} onRetry={recarregar} />
  }
  const dados = carga.dados
  const ativa = regras.find(r => r.situacao === 'ativa') ?? null

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-[180px] flex-1 space-y-1 text-sm font-medium sm:flex-none">
          <span>Dia</span>
          <input type="date" className={CAMPO} value={dia ?? dados.data} onChange={e => setDia(e.target.value || null)} />
        </label>
        <Button variant="outline" onClick={recarregar}><RefreshCw aria-hidden="true" /> Atualizar</Button>
        {gerenciar && !editando && (
          <Button onClick={() => setEditando(true)}>
            <Plus aria-hidden="true" /> {ativa ? 'Nova versão da regra' : 'Cadastrar regra'}
          </Button>
        )}
      </div>

      {editando && (
        <RegraForm
          base={ativa}
          onCancelar={() => setEditando(false)}
          onGravada={async () => { setEditando(false); await recarregar() }}
        />
      )}

      {!dados.configurado ? (
        <EmptyState
          icon={Scale}
          title="Dimensionamento não configurado"
          description={gerenciar
            ? 'Cadastre a regra da ILPI com os valores conferidos contra a RDC 502 vigente.'
            : 'O responsável técnico ainda não cadastrou a regra de dimensionamento desta ILPI.'}
        />
      ) : (
        <Resultado dados={dados} />
      )}

      {regras.length > 0 && <Historico regras={regras} />}
      {podeVerCategorias && <Categorias editar={podeEditarCategorias} onAlterada={recarregar} />}
    </div>
  )
}

function Resultado({ dados }: { dados: DadosDoDia }) {
  const r = dados.residentes
  const avisos = [
    dados.parcial && r && `${plural(r.sem_grau, 'residente ativo sem grau confirmado ficou fora da conta', 'residentes ativos sem grau confirmado ficaram fora da conta')}`,
    r && r.graus_vencidos > 0 && `${plural(r.graus_vencidos, 'grau vencido entrou na conta', 'graus vencidos entraram na conta')} (último grau confirmado)`,
    dados.escalas_sem_turno > 0 && `${plural(dados.escalas_sem_turno, 'escala sem turno não conta', 'escalas sem turno não contam')}`,
    dados.turnos_inativos > 0 && `${plural(dados.turnos_inativos, 'turno inativo da regra foi ignorado', 'turnos inativos da regra foram ignorados')}`,
  ].filter(Boolean) as string[]
  const turnos = Array.from(new Map(dados.itens.map(i => [i.turno_id, i.turno_nome])).entries())

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Regra versão {dados.regra_versao}
        {dados.referencia_normativa && <> · {dados.referencia_normativa}</>}
        {r && <> · {plural(r.ativos, 'residente ativo', 'residentes ativos')} ({GRAUS.map(g => `${g}: ${r.por_grau[g] ?? 0}`).join(', ')})</>}
      </p>
      {dados.parcial && <Alert variant="warning"><strong>Cálculo parcial.</strong> {avisos[0]}.</Alert>}
      {avisos.slice(dados.parcial ? 1 : 0).map(a => <Alert key={a} variant="info">{a[0].toUpperCase() + a.slice(1)}.</Alert>)}
      {dados.itens.length === 0 ? (
        <EmptyState icon={Scale} title="Nenhum turno ativo na regra" description="Os turnos da regra estão inativos ou foram removidos." />
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {turnos.map(([turnoId, nome]) => {
            const itens = dados.itens.filter(i => i.turno_id === turnoId)
            return (
              <li key={turnoId} className="glass rounded-card p-4">
                <section aria-label={`Turno ${nome}`} className="space-y-3">
                  <div className="flex items-baseline justify-between gap-2">
                    <h2 className="font-display text-titulo-secao text-brand-ink">{nome}</h2>
                    <span className="text-xs text-muted-foreground">{hora(itens[0].inicio, dados.fuso)}–{hora(itens[0].fim, dados.fuso)}</span>
                  </div>
                  <ul className="space-y-2">{itens.map(i => <ItemRequisito key={`${turnoId}-${i.requisito_indice}`} item={i} />)}</ul>
                </section>
              </li>
            )
          })}
        </ul>
      )}
      <p className="text-xs text-muted-foreground">Avisa, não bloqueia a escala. No turno em curso, quem está de plantão conta como escalado. Calculado em {formatDateTime(dados.gerado_em)}.</p>
    </div>
  )
}

function ItemRequisito({ item }: { item: ItemDimensionamento }) {
  const falta = item.situacao === 'insuficiente'
  return (
    <li className="space-y-1 rounded-md border border-border bg-card p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-foreground">{item.requisito}</span>
        {falta ? <Badge variant="danger">Faltam {item.faltam}</Badge> : <Badge variant="success">Suficiente</Badge>}
      </div>
      <p className="text-sm text-foreground">
        Necessário <strong>{item.necessario}</strong> · Escalado <strong className={falta ? 'text-critico-texto' : undefined}>{item.escalados}</strong>
        {item.presentes !== null && <> · Em plantão agora {item.presentes}</>}
      </p>
      <p className="text-xs text-muted-foreground">
        Conta: {item.categorias.map(c => ROTULO_CATEGORIA[c as CategoriaAssistencial] ?? c).join(', ')}
        {item.sem_categoria > 0 && <> · {plural(item.sem_categoria, 'escalado sem categoria não contou', 'escalados sem categoria não contaram')}: defina em “Categoria assistencial da equipe”, abaixo</>}
      </p>
    </li>
  )
}

function Historico({ regras }: { regras: Regra[] }) {
  return (
    <details className="glass rounded-card p-4">
      <summary className="flex min-h-[44px] cursor-pointer items-center gap-2 text-sm font-medium">
        <History className="size-4" aria-hidden="true" /> Versões da regra ({regras.length})
      </summary>
      <ul className="mt-3 space-y-3">
        {regras.map(r => (
          <li key={r.id} className="space-y-1 rounded-md border border-border bg-card p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">Versão {r.versao}</span>
              <Badge variant={r.situacao === 'ativa' ? 'brand' : 'neutral'}>{r.situacao === 'ativa' ? 'Ativa' : 'Substituída'}</Badge>
            </div>
            <p className="text-xs text-muted-foreground">
              {r.criado_por_nome ?? 'Autor não identificado'} · {formatDateTime(r.created_at)}
              {r.substituida_em && <> · substituída em {formatDateTime(r.substituida_em)}</>}
            </p>
            <p><span className="text-muted-foreground">Referência:</span> {r.referencia_normativa}</p>
            <p><span className="text-muted-foreground">Justificativa:</span> {r.justificativa}</p>
            <ul className="list-disc pl-5 text-xs text-muted-foreground">
              {r.requisitos.map(q => (
                <li key={q.nome}>
                  {q.nome}: {q.categorias.map(c => ROTULO_CATEGORIA[c]).join(', ')} · {GRAUS.map(g => `${g} 1:${q.residentes_por_profissional[g]}`).join(', ')} · mínimo {q.minimo}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </details>
  )
}

type RequisitoEditavel = Omit<Requisito, 'residentes_por_profissional' | 'minimo'> & {
  residentes_por_profissional: Record<string, string>
  minimo: string
}

function vazio(): RequisitoEditavel {
  return { nome: '', categorias: [], turno_ids: [], residentes_por_profissional: { 'Grau I': '', 'Grau II': '', 'Grau III': '' }, minimo: '1' }
}

function paraEditavel(q: Requisito): RequisitoEditavel {
  return {
    ...q,
    residentes_por_profissional: Object.fromEntries(GRAUS.map(g => [g, String(q.residentes_por_profissional[g])])),
    minimo: String(q.minimo),
  }
}

function inteiro(valor: string, min: number, max: number) {
  const n = Number(valor)
  return valor.trim() !== '' && Number.isInteger(n) && n >= min && n <= max ? n : null
}

/** Erros de preenchimento; o backend valida de novo (a tela não é fonte de verdade). */
export function validarRegra(requisitos: RequisitoEditavel[], referencia: string, justificativa: string): string[] {
  const erros: string[] = []
  if (requisitos.length === 0) erros.push('Inclua pelo menos um requisito.')
  const nomes = new Set<string>()
  requisitos.forEach((q, i) => {
    const rotulo = q.nome.trim() || `Requisito ${i + 1}`
    if (!q.nome.trim()) erros.push(`Requisito ${i + 1}: informe o nome.`)
    else if (nomes.has(q.nome.trim().toLowerCase())) erros.push(`${rotulo}: nome repetido.`)
    nomes.add(q.nome.trim().toLowerCase())
    if (q.categorias.length === 0) erros.push(`${rotulo}: escolha ao menos uma categoria que conta.`)
    if (q.turno_ids.length === 0) erros.push(`${rotulo}: escolha ao menos um turno.`)
    GRAUS.forEach(g => {
      if (inteiro(q.residentes_por_profissional[g], 1, 1000) === null) erros.push(`${rotulo}: residentes por profissional no ${g} deve ser um número inteiro de 1 a 1000.`)
    })
    if (inteiro(q.minimo, 0, 100) === null) erros.push(`${rotulo}: mínimo deve ser um número inteiro de 0 a 100.`)
  })
  if (referencia.trim().length < 3) erros.push('Informe a referência normativa (ex.: artigo e versão da norma conferida).')
  if (justificativa.trim().length < 3) erros.push('Informe a justificativa.')
  return erros
}

function RegraForm({ base, onCancelar, onGravada }: { base: Regra | null; onCancelar: () => void; onGravada: () => Promise<void> }) {
  const [turnos, setTurnos] = useState<Turno[]>([])
  const [requisitos, setRequisitos] = useState<RequisitoEditavel[]>(() => base ? base.requisitos.map(paraEditavel) : [vazio()])
  const [referencia, setReferencia] = useState(base?.referencia_normativa ?? '')
  const [justificativa, setJustificativa] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    escalaApi.turnos().then(t => setTurnos(t.filter(x => x.situacao === 'ativo'))).catch(() => setTurnos([]))
  }, [])

  function alterar(i: number, parcial: Partial<RequisitoEditavel>) {
    setRequisitos(rs => rs.map((q, j) => (j === i ? { ...q, ...parcial } : q)))
  }

  function alternar<T>(lista: T[], valor: T) {
    return lista.includes(valor) ? lista.filter(x => x !== valor) : [...lista, valor]
  }

  async function enviar(e: FormEvent) {
    e.preventDefault()
    const encontrados = validarRegra(requisitos, referencia, justificativa)
    setErros(encontrados)
    if (encontrados.length > 0) return
    setEnviando(true)
    try {
      await dimensionamentoApi.gravarRegra({
        referencia_normativa: referencia.trim(),
        justificativa: justificativa.trim(),
        requisitos: requisitos.map(q => ({
          nome: q.nome.trim(),
          categorias: q.categorias,
          turno_ids: q.turno_ids,
          residentes_por_profissional: Object.fromEntries(GRAUS.map(g => [g, Number(q.residentes_por_profissional[g])])) as Requisito['residentes_por_profissional'],
          minimo: Number(q.minimo),
        })),
      })
      await onGravada()
    } catch (err) {
      setErros([mensagemDeErro(err, 'Não foi possível gravar a regra.')])
    } finally {
      setEnviando(false)
    }
  }

  return (
    <form onSubmit={enviar} aria-label="Regra de dimensionamento" className="glass space-y-4 rounded-card p-4" noValidate>
      <h2 className="font-display text-titulo-secao text-brand-ink">{base ? `Nova versão (substitui a versão ${base.versao})` : 'Cadastrar regra'}</h2>
      <Alert variant="warning">
        Confira cada valor contra o texto vigente da RDC 502 antes de gravar. O FacILPI não traz valores prontos:
        proporções, categorias que contam e arredondamento são responsabilidade do RT.
      </Alert>
      {requisitos.map((q, i) => (
        <fieldset key={i} className="space-y-3 rounded-md border border-border bg-card p-3">
          <legend className="px-1 text-sm font-medium">Requisito {i + 1}</legend>
          <label className="block space-y-1 text-sm font-medium">
            <span>Nome</span>
            <input className={CAMPO} value={q.nome} maxLength={80} placeholder="Ex.: Cuidado direto" onChange={e => alterar(i, { nome: e.target.value })} />
          </label>
          <div className="space-y-1">
            <p className="text-sm font-medium">Categorias que contam</p>
            <div className="flex flex-wrap gap-2">
              {CATEGORIAS_DO_REQUISITO.map(c => (
                <label key={c} className="flex min-h-[44px] items-center gap-2 rounded-md border border-border px-3 text-sm">
                  <input type="checkbox" checked={q.categorias.includes(c)} onChange={() => alterar(i, { categorias: alternar<CategoriaDoRequisito>(q.categorias, c) })} />
                  {ROTULO_CATEGORIA[c]}
                </label>
              ))}
            </div>
          </div>
          <div className="space-y-1">
            <p className="text-sm font-medium">Turnos</p>
            {turnos.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nenhum turno ativo. Cadastre os turnos na aba Turnos.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {turnos.map(t => (
                  <label key={t.id} className="flex min-h-[44px] items-center gap-2 rounded-md border border-border px-3 text-sm">
                    <input type="checkbox" checked={q.turno_ids.includes(t.id)} onChange={() => alterar(i, { turno_ids: alternar(q.turno_ids, t.id) })} />
                    {t.nome} ({t.hora_inicio}–{t.hora_fim})
                  </label>
                ))}
              </div>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {GRAUS.map(g => (
              <label key={g} className="space-y-1 text-sm font-medium">
                <span>Residentes por profissional — {g}</span>
                <input type="number" inputMode="numeric" min={1} max={1000} className={CAMPO} value={q.residentes_por_profissional[g]}
                  onChange={e => alterar(i, { residentes_por_profissional: { ...q.residentes_por_profissional, [g]: e.target.value } })} />
              </label>
            ))}
            <label className="space-y-1 text-sm font-medium">
              <span>Mínimo por turno</span>
              <input type="number" inputMode="numeric" min={0} max={100} className={CAMPO} value={q.minimo} onChange={e => alterar(i, { minimo: e.target.value })} />
            </label>
          </div>
          {requisitos.length > 1 && (
            <Button type="button" variant="outline" onClick={() => setRequisitos(rs => rs.filter((_, j) => j !== i))}>
              <Trash2 aria-hidden="true" /> Remover requisito
            </Button>
          )}
        </fieldset>
      ))}
      <Button type="button" variant="outline" onClick={() => setRequisitos(rs => [...rs, vazio()])}><Plus aria-hidden="true" /> Adicionar requisito</Button>
      <label className="block space-y-1 text-sm font-medium">
        <span>Referência normativa</span>
        <input className={CAMPO} value={referencia} maxLength={500} placeholder="Ex.: RDC 502/2021, artigo conferido em dd/mm/aaaa" onChange={e => setReferencia(e.target.value)} />
      </label>
      <label className="block space-y-1 text-sm font-medium">
        <span>Justificativa</span>
        <textarea className={`${CAMPO} min-h-[88px] py-2`} value={justificativa} maxLength={2000} onChange={e => setJustificativa(e.target.value)} />
      </label>
      {erros.length > 0 && (
        <Alert variant="error"><ul className="list-disc pl-4">{erros.map(x => <li key={x}>{x}</li>)}</ul></Alert>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={enviando}>{enviando ? 'Gravando…' : 'Gravar regra'}</Button>
        <Button type="button" variant="outline" onClick={onCancelar}>Cancelar</Button>
      </div>
    </form>
  )
}

function Categorias({ editar, onAlterada }: { editar: boolean; onAlterada: () => Promise<void> }) {
  const [lista, setLista] = useState<CategoriaFuncionario[] | null>(null)
  const [erro, setErro] = useState('')

  const carregar = useCallback(async () => {
    try {
      setLista((await dimensionamentoApi.categorias()).filter(f => f.situacao === 'ativo'))
    } catch (e) {
      setErro(mensagemDeErro(e, 'Não foi possível carregar as categorias.'))
    }
  }, [])
  useEffect(() => { void carregar() }, [carregar])

  async function definir(id: string, valor: string) {
    setErro('')
    try {
      await dimensionamentoApi.definirCategoria(id, (valor || null) as CategoriaAssistencial | null)
      await carregar()
      await onAlterada()
    } catch (e) {
      setErro(mensagemDeErro(e, 'Não foi possível alterar a categoria.'))
    }
  }

  const semCategoria = lista?.filter(f => f.categoria === null).length ?? 0
  return (
    <details className="glass rounded-card p-4" open={semCategoria > 0}>
      <summary className="flex min-h-[44px] cursor-pointer items-center gap-2 text-sm font-medium">
        <Users className="size-4" aria-hidden="true" /> Categoria assistencial da equipe
        {semCategoria > 0 && <Badge variant="warning">{plural(semCategoria, 'sem categoria', 'sem categoria')}</Badge>}
      </summary>
      <p className="mt-2 text-xs text-muted-foreground">Só quem tem categoria entra na conta. A categoria descreve a função; não dá acesso a nada.</p>
      {erro && <Alert variant="error" className="mt-2">{erro}</Alert>}
      {lista === null ? <Skeleton className="mt-3 h-16 w-full" /> : (
        <ul className="mt-3 divide-y divide-border">
          {lista.map(f => (
            <li key={f.funcionario_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span className="text-sm font-medium">{f.funcionario_nome}</span>
              {editar ? (
                <select aria-label={`Categoria de ${f.funcionario_nome}`} className={`${CAMPO} sm:w-64`} value={f.categoria ?? ''}
                  onChange={e => void definir(f.funcionario_id, e.target.value)}>
                  <option value="">Sem categoria</option>
                  {CATEGORIAS.map(c => <option key={c} value={c}>{ROTULO_CATEGORIA[c]}</option>)}
                </select>
              ) : (
                <span className="text-sm text-muted-foreground">{f.categoria ? ROTULO_CATEGORIA[f.categoria] : 'Sem categoria'}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </details>
  )
}
