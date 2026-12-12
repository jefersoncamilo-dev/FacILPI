import { useCallback, useEffect, useState } from 'react'
import { History } from 'lucide-react'
import { api, formatDateTime, mensagemDeErro } from '../services/api'
import { instanteLocal } from '../lib/tempo'
import { Button } from '../components/ui/button'
import { Input, Label } from '../components/ui/input'
import { Alert, Skeleton } from '../components/ui/feedback'
import { EmptyState, AcessoNegado } from '../components/ui/states'

export interface DetalheAuditoria {
  campo: string
  rotulo: string
  antes: unknown
  depois: unknown
}

export interface ItemAuditoria {
  id: string
  acao: string
  acao_rotulo?: string
  entidade: string | null
  registro_id: string | null
  usuario_nome: string | null
  valores_anteriores: string | null
  valores_posteriores: string | null
  detalhes?: DetalheAuditoria[]
  created_at: string
}

interface Pessoa { id: string; nome: string }

const PAGINA = 50
const SELECT = 'flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'
const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/

function valor(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'string' && ISO.test(v)) return formatDateTime(v)
  return String(v)
}

/**
 * Trilha de auditoria da instituição da sessão. Só leitura.
 * #387 (E2.7): ação com nome legível, detalhes com nomes no lugar de IDs e
 * filtros por texto parcial, pessoa, residente e período.
 */
export function Auditoria() {
  const [itens, setItens] = useState<ItemAuditoria[] | null>(null)
  const [texto, setTexto] = useState('')
  const [pessoa, setPessoa] = useState('')
  const [residente, setResidente] = useState('')
  const [de, setDe] = useState('')
  const [ate, setAte] = useState('')
  const [pessoas, setPessoas] = useState<Pessoa[]>([])
  const [fim, setFim] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [proibido, setProibido] = useState(false)

  const buscar = useCallback(async (skip: number, base: ItemAuditoria[]) => {
    setErro(null)
    try {
      const params: Record<string, string | number> = { skip, limit: PAGINA }
      if (texto.trim()) params.texto = texto.trim()
      if (pessoa) params.usuario_id = pessoa
      if (residente.trim()) params.residente = residente.trim()
      const inicio = de ? instanteLocal(de, '00:00') : null
      const fimDia = ate ? instanteLocal(ate, '23:59') : null
      if (inicio) params.de = inicio.toISOString()
      if (fimDia) params.ate = new Date(fimDia.getTime() + 59_999).toISOString()
      const { data } = await api.get<ItemAuditoria[]>('/auditoria/', { params })
      setItens([...base, ...data])
      setFim(data.length < PAGINA)
    } catch (e: any) {
      if (e?.response?.status === 403) setProibido(true)
      else setErro(mensagemDeErro(e, 'Não foi possível carregar a auditoria.'))
    }
  }, [texto, pessoa, residente, de, ate])

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { buscar(0, []) }, [])
  useEffect(() => {
    api.get<Pessoa[]>('/auditoria/pessoas').then(r => setPessoas(r.data || [])).catch(() => setPessoas([]))
  }, [])

  if (proibido) return <AcessoNegado oque="a auditoria" />
  // E3.2 (D62): nada da tela (nem os filtros) antes de saber se há acesso.
  if (itens === null && !erro) {
    return <div className="space-y-3" aria-label="Carregando auditoria"><Skeleton className="h-10 w-48" /><Skeleton className="h-24 w-full" /></div>
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="font-display text-titulo-tela text-brand-ink">Auditoria</h1>
        <p className="mt-1 text-apoio text-muted-foreground">Quem fez o quê e quando nesta instituição.</p>
      </header>
      <form className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 lg:items-end" onSubmit={e => { e.preventDefault(); buscar(0, []) }}>
        <div className="space-y-1">
          <Label htmlFor="aud-texto">Ação</Label>
          <Input id="aud-texto" value={texto} onChange={e => setTexto(e.target.value)} placeholder="Ex.: estorno, prescrição, negado" />
        </div>
        <div className="space-y-1">
          <Label htmlFor="aud-pessoa">Pessoa</Label>
          <select id="aud-pessoa" className={SELECT} value={pessoa} onChange={e => setPessoa(e.target.value)}>
            <option value="">Todas</option>
            {pessoas.map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="aud-residente">Residente</Label>
          <Input id="aud-residente" value={residente} onChange={e => setResidente(e.target.value)} placeholder="Nome ou parte do nome" />
        </div>
        <div className="space-y-1"><Label htmlFor="aud-de">De</Label><Input id="aud-de" type="date" value={de} onChange={e => setDe(e.target.value)} /></div>
        <div className="space-y-1"><Label htmlFor="aud-ate">Até</Label><Input id="aud-ate" type="date" value={ate} onChange={e => setAte(e.target.value)} /></div>
        <Button type="submit" variant="outline">Filtrar</Button>
      </form>
      {erro && <Alert variant="error">{erro}</Alert>}
      {!itens && !erro && <Skeleton className="h-64 w-full rounded-card" />}
      {itens?.length === 0 && <EmptyState icon={History} title="Nenhum registro encontrado" description="Mude os filtros para ver outros registros." />}
      {!!itens?.length && (
        <ul className="space-y-3">
          {itens.map(i => {
            const detalhes = i.detalhes ?? []
            const temAntes = detalhes.some(d => d.antes !== null && d.antes !== undefined)
            return (
              <li key={i.id} className="rounded-card border border-border bg-card p-4">
                <p className="break-words font-semibold text-foreground">{i.acao_rotulo || i.acao}</p>
                <p className="text-apoio text-muted-foreground">{formatDateTime(i.created_at)} · {i.usuario_nome || 'Sistema'}</p>
                {detalhes.length > 0 && (
                  <details className="mt-2 text-apoio">
                    <summary className="cursor-pointer">Ver detalhes</summary>
                    <dl className="mt-2 grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-3 gap-y-1">
                      {detalhes.map(d => (
                        <div key={d.campo} className="contents">
                          <dt className="text-muted-foreground">{d.rotulo}</dt>
                          <dd className="break-words text-foreground">
                            {temAntes && d.antes !== null && d.antes !== undefined && d.antes !== d.depois
                              ? <>{valor(d.antes)} → {valor(d.depois)}</>
                              : valor(d.depois ?? d.antes)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </details>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {!!itens?.length && !fim && <Button variant="outline" onClick={() => buscar(itens.length, itens)}>Carregar mais</Button>}
    </div>
  )
}
