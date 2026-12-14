import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { ChevronDown, Loader2, Scale } from 'lucide-react'
import { api, formatDate, formatDateTime, mensagemDeErro } from '../../services/api'
import { usePermissoesOuPadrao } from '../../context/PermissoesContext'
import {
  MARCACOES, quemRespondePorQue, representacaoApi, ROTULO_SITUACAO_REPRESENTACAO, TIPOS_DOCUMENTO_REPRESENTACAO,
  type LeituraRepresentacao, type NovaRepresentacao, type Representacao, type SituacaoRepresentacao,
} from '../../services/representacaoLegal'
import type { Familiar } from './FamiliaresResidente'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Dialog, DialogContent } from '../ui/dialog'
import { Input, Label } from '../ui/input'
import { cn } from '../../lib/utils'

const normal = (t?: string | null) => (t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()
const ehResponsavel = (f: Familiar) => normal(f.tipo_responsabilidade).includes('responsavel')

/**
 * Pós-QA E4.3 (D3; P20): quem responde pelo residente e por quê. A equipe vê
 * a situação, o curador e as marcações; processo, vara e documento aparecem só
 * quando o backend os manda (Serviço Social, RT e Gestor). Sem texto jurídico
 * e sem selo de "interditado". Mudar registra uma nova versão; a anterior fica
 * no histórico.
 */
export function RepresentacaoLegal({ residenteId }: { residenteId: string }) {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status !== 'carregando' && status !== 'sem_provider' && pode('representacao_legal:ler')
  const [dados, setDados] = useState<LeituraRepresentacao | null>(null)
  const [erro, setErro] = useState('')
  const [registrando, setRegistrando] = useState(false)
  const [historicoAberto, setHistoricoAberto] = useState(false)
  const [aviso, setAviso] = useState('')

  const carregar = useCallback(() => {
    setErro('')
    representacaoApi.ler(residenteId).then(setDados).catch(e => setErro(mensagemDeErro(e, 'Não foi possível carregar a representação legal.')))
  }, [residenteId])

  useEffect(() => { if (podeLer) carregar() }, [podeLer, carregar])

  if (!podeLer) return null
  const vigente = dados?.vigente ?? null
  const anteriores = dados?.historico.filter(r => r.registro === 'encerrada') ?? []

  return (
    <section className="card space-y-3 p-4 md:col-span-2" aria-label="Representação legal">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-titulo-cartao text-brand-ink">
          <Scale className="size-4 text-muted-foreground" aria-hidden="true" /> Representação legal
        </h2>
        {pode('representacao_legal:registrar') && dados && (
          <Button variant="outline" onClick={() => { setAviso(''); setRegistrando(true) }}>
            {vigente ? 'Registrar mudança' : 'Registrar representação'}
          </Button>
        )}
      </div>
      {aviso && <Alert variant="success">{aviso}</Alert>}
      {erro ? <p role="alert" className="text-sm text-critico-texto">{erro}</p>
        : !dados ? <p className="text-sm text-muted-foreground">Carregando…</p>
        : !vigente ? <p className="text-sm text-muted-foreground">Nenhuma representação legal registrada.</p>
        : <Resumo r={vigente} />}

      {anteriores.length > 0 && (
        <div className="border-t border-border pt-2">
          <button type="button" onClick={() => setHistoricoAberto(v => !v)} aria-expanded={historicoAberto}
            className="flex min-h-[44px] items-center gap-2 text-sm font-medium text-primary">
            <ChevronDown className={cn('size-4 transition-transform', historicoAberto && 'rotate-180')} aria-hidden="true" />
            Histórico ({anteriores.length})
          </button>
          {historicoAberto && (
            <ol className="space-y-3">
              {anteriores.map(r => (
                <li key={r.id} className="rounded-lg bg-muted px-3 py-2 text-sm">
                  <Resumo r={r} />
                  <p className="mt-1 text-xs text-muted-foreground">
                    Encerrada em {formatDateTime(r.encerrado_em)}{r.encerrado_por_nome ? ` por ${r.encerrado_por_nome}` : ''}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      {registrando && (
        <RegistrarRepresentacao residenteId={residenteId} atual={vigente} aoFechar={() => setRegistrando(false)}
          aoSalvar={() => { setRegistrando(false); setAviso('Representação legal registrada.'); carregar() }} />
      )}
    </section>
  )
}

/**
 * E4.3: uma linha "quem responde por quê" para a faixa do residente
 * (cabeçalho do prontuário e Emergência). Só a situação, o curador e as
 * marcações, que toda a equipe com `representacao_legal:ler` vê. Sem
 * representação registrada (ou "não tem"), não ocupa espaço.
 */
export function QuemResponde({ residenteId }: { residenteId: string }) {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status !== 'carregando' && status !== 'sem_provider' && pode('representacao_legal:ler')
  const [vigente, setVigente] = useState<Representacao | null>(null)

  useEffect(() => {
    if (!podeLer) return
    let ativo = true
    representacaoApi.ler(residenteId).then(d => { if (ativo) setVigente(d.vigente) }).catch(() => { if (ativo) setVigente(null) })
    return () => { ativo = false }
  }, [podeLer, residenteId])

  if (!podeLer || !vigente || (vigente.situacao !== 'tem' && vigente.situacao !== 'em_processo')) return null
  const responde = quemRespondePorQue(vigente)
  return (
    <p className="flex items-start gap-2 text-sm text-foreground" aria-label="Quem responde pelo residente">
      <Scale className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span>
        {vigente.situacao === 'em_processo' ? 'Representação legal em processo judicial' : 'Representante legal'}
        {vigente.curador && <>: <strong>{vigente.curador.nome}</strong>{vigente.curador.parentesco ? ` (${vigente.curador.parentesco})` : ''}</>}
        {responde && <span className="text-muted-foreground"> · responde por {responde}</span>}
      </span>
    </p>
  )
}

function Resumo({ r }: { r: Representacao }) {
  const responde = quemRespondePorQue(r)
  return (
    <div className="space-y-1 text-sm">
      <p className="font-medium text-foreground">{ROTULO_SITUACAO_REPRESENTACAO[r.situacao]}</p>
      {r.curador && (
        <p className="text-foreground">
          Curador(a): <strong>{r.curador.nome}</strong>{r.curador.parentesco ? ` (${r.curador.parentesco})` : ''}
        </p>
      )}
      {responde && <p className="text-muted-foreground">Responde por: {responde}.</p>}
      {r.detalhes && (
        <dl className="grid gap-x-4 gap-y-1 pt-1 text-xs sm:grid-cols-2">
          {r.detalhes.data_decisao && <Par rotulo="Data da decisão">{formatDate(r.detalhes.data_decisao)}</Par>}
          {r.detalhes.vara_comarca && <Par rotulo="Vara ou comarca">{r.detalhes.vara_comarca}</Par>}
          {r.detalhes.numero_processo && <Par rotulo="Número do processo">{r.detalhes.numero_processo}</Par>}
          {r.detalhes.documento && <Par rotulo="Documento">{r.detalhes.documento.tipo} · {r.detalhes.documento.situacao}</Par>}
          {r.detalhes.observacoes && <Par rotulo="Observações">{r.detalhes.observacoes}</Par>}
        </dl>
      )}
      <p className="text-xs text-muted-foreground">
        Registrado em {formatDateTime(r.criado_em)}{r.criado_por_nome ? ` por ${r.criado_por_nome}` : ''}
      </p>
    </div>
  )
}

function Par({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return <div><dt className="text-muted-foreground">{rotulo}</dt><dd className="font-medium text-foreground">{children}</dd></div>
}

type Doc = { id: string; tipo: string; situacao: string }

function RegistrarRepresentacao({ residenteId, atual, aoFechar, aoSalvar }: {
  residenteId: string
  atual: Representacao | null
  aoFechar: () => void
  aoSalvar: () => void
}) {
  const [situacao, setSituacao] = useState<SituacaoRepresentacao>(atual?.situacao ?? 'tem')
  const [curador, setCurador] = useState(atual?.curador?.id ?? '')
  const [marcas, setMarcas] = useState(() => ({
    responde_acompanhamento: atual?.responde.acompanhamento ?? false,
    responde_beneficios: atual?.responde.beneficios ?? false,
    responde_bancario: atual?.responde.bancario ?? false,
    acompanha_saude: atual?.responde.saude ?? false,
  }))
  const [texto, setTexto] = useState({
    data_decisao: atual?.detalhes?.data_decisao ?? '', vara_comarca: atual?.detalhes?.vara_comarca ?? '',
    numero_processo: atual?.detalhes?.numero_processo ?? '', observacoes: atual?.detalhes?.observacoes ?? '',
    documento_id: atual?.detalhes?.documento?.id ?? '',
  })
  const [familiares, setFamiliares] = useState<Familiar[] | null>(null)
  const [docs, setDocs] = useState<Doc[]>([])
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)
  const semRepresentacao = situacao === 'nao_tem' || situacao === 'nao_informado'
  const responsavel = familiares?.find(ehResponsavel)

  useEffect(() => {
    api.get<Familiar[]>('/familiares/', { params: { residente_id: residenteId } })
      .then(r => setFamiliares(r.data || [])).catch(() => setFamiliares([]))
    api.get<Doc[]>('/documentos/', { params: { residente_id: residenteId, limit: 500 } })
      .then(r => setDocs((r.data || []).filter(d => TIPOS_DOCUMENTO_REPRESENTACAO.some(t => normal(t) === normal(d.tipo)))))
      .catch(() => setDocs([]))
  }, [residenteId])

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    const corpo: NovaRepresentacao = semRepresentacao
      ? { situacao, responde_acompanhamento: false, responde_beneficios: false, responde_bancario: false, acompanha_saude: false }
      : {
        situacao, ...marcas, curador_familiar_id: curador || null,
        data_decisao: texto.data_decisao || null, vara_comarca: texto.vara_comarca.trim() || null,
        numero_processo: texto.numero_processo.trim() || null, documento_id: texto.documento_id || null,
      }
    corpo.observacoes = texto.observacoes.trim() || null
    if (situacao === 'tem' && !curador) { setErro('Escolha o familiar que é o curador.'); return }
    setSalvando(true)
    try {
      await representacaoApi.registrar(residenteId, corpo)
      aoSalvar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível registrar.'))
    } finally {
      setSalvando(false)
    }
  }

  const SELECT = 'flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'
  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title={atual ? 'Registrar mudança na representação legal' : 'Registrar representação legal'}
        description={atual ? 'A representação atual fica no histórico, com data e autor.' : 'Quem responde pelo residente e por quê.'}>
        <form onSubmit={salvar} className="space-y-4">
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">Situação</legend>
            {(Object.keys(ROTULO_SITUACAO_REPRESENTACAO) as SituacaoRepresentacao[]).map(s => (
              <label key={s} className="flex min-h-[44px] items-center gap-3 text-sm">
                <input type="radio" name="rep-situacao" className="size-5" checked={situacao === s} onChange={() => setSituacao(s)} />
                {ROTULO_SITUACAO_REPRESENTACAO[s]}
              </label>
            ))}
          </fieldset>

          {!semRepresentacao && (
            <>
              <div className="space-y-2">
                <Label htmlFor="rep-curador">Curador(a){situacao === 'em_processo' ? ' (se já houver)' : ''}</Label>
                {familiares === null ? <p className="text-sm text-muted-foreground">Carregando familiares…</p>
                  : familiares.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Cadastre o familiar primeiro, em Familiares e responsáveis.</p>
                  ) : (
                    <>
                      <select id="rep-curador" value={curador} onChange={e => setCurador(e.target.value)} className={SELECT}>
                        <option value="">Nenhum</option>
                        {familiares.map(f => (
                          <option key={f.id} value={f.id}>{f.nome}{f.parentesco ? ` (${f.parentesco})` : ''}{ehResponsavel(f) ? ' · responsável' : ''}</option>
                        ))}
                      </select>
                      {responsavel && curador !== responsavel.id && (
                        <Button type="button" variant="ghost" size="sm" onClick={() => setCurador(responsavel.id)}>
                          Mesma pessoa do responsável ({responsavel.nome})
                        </Button>
                      )}
                    </>
                  )}
              </div>
              <fieldset className="space-y-1">
                <legend className="text-sm font-medium text-foreground">Responde por</legend>
                {MARCACOES.map(m => (
                  <label key={m.chave} className="flex min-h-[44px] items-center gap-3 text-sm">
                    <input type="checkbox" className="size-5" checked={marcas[m.campo as keyof typeof marcas]}
                      onChange={e => setMarcas(v => ({ ...v, [m.campo]: e.target.checked }))} />
                    {m.rotulo}
                  </label>
                ))}
              </fieldset>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="rep-data">Data da decisão</Label>
                  <Input id="rep-data" type="date" value={texto.data_decisao} onChange={e => setTexto(t => ({ ...t, data_decisao: e.target.value }))} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="rep-vara">Vara ou comarca</Label>
                  <Input id="rep-vara" maxLength={255} value={texto.vara_comarca} onChange={e => setTexto(t => ({ ...t, vara_comarca: e.target.value }))} />
                </div>
                <div className="space-y-1 sm:col-span-2">
                  <Label htmlFor="rep-processo">Número do processo</Label>
                  <Input id="rep-processo" maxLength={100} value={texto.numero_processo} onChange={e => setTexto(t => ({ ...t, numero_processo: e.target.value }))} />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="rep-documento">Documento anexo</Label>
                <select id="rep-documento" value={texto.documento_id} onChange={e => setTexto(t => ({ ...t, documento_id: e.target.value }))} className={SELECT}>
                  <option value="">Nenhum</option>
                  {docs.map(d => <option key={d.id} value={d.id}>{d.tipo} · {d.situacao}</option>)}
                </select>
                <Link to={`/documentos?${new URLSearchParams({ residente: residenteId })}`} className="inline-flex min-h-[44px] items-center text-sm font-semibold text-primary hover:underline">
                  Cadastrar e anexar o termo em Documentos
                </Link>
              </div>
            </>
          )}
          <div className="space-y-1">
            <Label htmlFor="rep-obs">Observações</Label>
            <textarea id="rep-obs" rows={2} maxLength={4000} value={texto.observacoes} onChange={e => setTexto(t => ({ ...t, observacoes: e.target.value }))}
              className="w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40" />
          </div>
          {erro && <Alert variant="error">{erro}</Alert>}
          <Button type="submit" className="w-full" disabled={salvando}>
            {salvando ? <><Loader2 className="animate-spin" aria-hidden="true" /> Salvando…</> : 'Registrar'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
