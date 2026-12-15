import { useCallback, useEffect, useState } from 'react'
import { ChevronDown, ClipboardList, Loader2 } from 'lucide-react'
import { formatDate, formatDateTime, mensagemDeErro } from '../../services/api'
import { usePermissoesOuPadrao } from '../../context/PermissoesContext'
import {
  anamneseApi, CAMPOS_ANAMNESE, type CampoAnamnese, type ConteudoAnamnese, type VersaoAnamnese,
} from '../../services/anamneseSocial'
import { avaliacoesApi, escalaCorrespondente, type Avaliacao, type Escala } from '../../services/avaliacoes'
import { getIntercorrencias } from '../../services/intercorrencias'
import { getPrescricoes } from '../../services/medicacao'
import { useAlergiasResidente } from '../../hooks/useAlergias'
import { useContextoResidente } from '../../hooks/useContextoResidente'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Dialog, DialogContent } from '../ui/dialog'
import { Label } from '../ui/input'
import { cn } from '../../lib/utils'

const AREA_TEXTO = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

/** "Ana Social · CRESS 12345/SP · 20/09/2026 10:00" */
export function autoriaDaVersao(v: Pick<VersaoAnamnese, 'autor_nome' | 'autor_registro' | 'created_at'>): string {
  return [v.autor_nome, v.autor_registro, formatDateTime(v.created_at)].filter(Boolean).join(' · ')
}

/**
 * Pós-QA E4.4 (P21, P22): anamnese social versionada, no padrão do PIA.
 * O Serviço Social registra; a equipe técnica lê. Salvar cria a versão
 * seguinte e a anterior fica no histórico. Não repete Katz, alergias,
 * medicação nem quedas: o resumo de leitura abaixo vem dessas fontes.
 * `somenteLeitura`: no PIA, ao lado, para consulta (sem copiar texto).
 */
export function AnamneseSocial({ residenteId, somenteLeitura = false, comResumo = true, aoMudar }: {
  residenteId: string
  somenteLeitura?: boolean
  comResumo?: boolean
  aoMudar?: () => void
}) {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status !== 'carregando' && status !== 'sem_provider' && pode('anamnese_social:ler')
  const podeRegistrar = !somenteLeitura && pode('anamnese_social:registrar')
  const [versoes, setVersoes] = useState<VersaoAnamnese[] | null>(null)
  const [erro, setErro] = useState('')
  const [editando, setEditando] = useState(false)
  const [historicoAberto, setHistoricoAberto] = useState(false)
  const [aviso, setAviso] = useState('')

  const carregar = useCallback(() => {
    setErro('')
    anamneseApi.versoes(residenteId).then(setVersoes)
      .catch(e => setErro(mensagemDeErro(e, 'Não foi possível carregar a anamnese social.')))
  }, [residenteId])

  useEffect(() => { if (podeLer) carregar() }, [podeLer, carregar])

  if (!podeLer) return null
  const vigente = versoes?.[0] ?? null
  const anteriores = versoes?.slice(1) ?? []

  return (
    <section className="card space-y-3 p-4 md:col-span-2" aria-label="Anamnese social">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-titulo-cartao text-brand-ink">
          <ClipboardList className="size-4 text-muted-foreground" aria-hidden="true" /> Anamnese social
        </h2>
        {podeRegistrar && versoes && (
          <Button variant="outline" onClick={() => { setAviso(''); setEditando(true) }}>
            {vigente ? 'Nova versão' : 'Registrar anamnese'}
          </Button>
        )}
      </div>
      {aviso && <Alert variant="success">{aviso}</Alert>}
      {erro ? <p role="alert" className="text-sm text-critico-texto">{erro}</p>
        : !versoes ? <p className="text-sm text-muted-foreground">Carregando…</p>
        : !vigente ? <p className="text-sm text-muted-foreground">Anamnese social ainda não registrada.</p>
        : <ConteudoVersao v={vigente} />}

      {comResumo && <ResumoDeLeitura residenteId={residenteId} />}

      {anteriores.length > 0 && (
        <div className="border-t border-border pt-2">
          <button type="button" onClick={() => setHistoricoAberto(v => !v)} aria-expanded={historicoAberto}
            className="flex min-h-[44px] items-center gap-2 text-sm font-medium text-primary">
            <ChevronDown className={cn('size-4 transition-transform', historicoAberto && 'rotate-180')} aria-hidden="true" />
            Versões anteriores ({anteriores.length})
          </button>
          {historicoAberto && (
            <ol className="space-y-3">
              {anteriores.map(v => <li key={v.id} className="rounded-lg bg-muted px-3 py-2"><ConteudoVersao v={v} /></li>)}
            </ol>
          )}
        </div>
      )}

      {editando && (
        <RegistrarAnamnese residenteId={residenteId} atual={vigente} aoFechar={() => setEditando(false)}
          aoSalvar={() => { setEditando(false); setAviso('Nova versão da anamnese salva.'); carregar(); aoMudar?.() }} />
      )}
    </section>
  )
}

export function ConteudoVersao({ v }: { v: VersaoAnamnese }) {
  const preenchidos = CAMPOS_ANAMNESE.filter(([c]) => v[c])
  return (
    <div className="space-y-2 text-sm">
      <p className="text-xs text-muted-foreground">Versão {v.versao} · {autoriaDaVersao(v)}</p>
      <dl className="space-y-2">
        {preenchidos.map(([c, rotulo]) => (
          <div key={c}>
            <dt className="font-medium text-foreground">{rotulo}</dt>
            <dd className="whitespace-pre-wrap text-foreground">{v[c]}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function RegistrarAnamnese({ residenteId, atual, aoFechar, aoSalvar }: {
  residenteId: string
  atual: VersaoAnamnese | null
  aoFechar: () => void
  aoSalvar: () => void
}) {
  // A versão nova parte da vigente: só se reescreve o que mudou.
  const [form, setForm] = useState<Record<CampoAnamnese, string>>(
    () => Object.fromEntries(CAMPOS_ANAMNESE.map(([c]) => [c, atual?.[c] ?? ''])) as Record<CampoAnamnese, string>)
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    const dados = Object.fromEntries(CAMPOS_ANAMNESE.map(([c]) => [c, form[c].trim() || null])) as ConteudoAnamnese
    if (!Object.values(dados).some(Boolean)) { setErro('Preencha ao menos um campo.'); return }
    setSalvando(true)
    try {
      await anamneseApi.registrar(residenteId, dados)
      aoSalvar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível salvar a anamnese.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title={atual ? `Nova versão da anamnese (versão ${atual.versao + 1})` : 'Registrar anamnese social'}
        description="Salvar cria uma nova versão; a anterior fica guardada. Autor, data e CRESS são registrados pelo sistema.">
        <form onSubmit={salvar} className="space-y-4">
          {CAMPOS_ANAMNESE.map(([c, rotulo]) => (
            <div key={c} className="space-y-1">
              <Label htmlFor={`anamnese-${c}`}>{rotulo}</Label>
              <textarea id={`anamnese-${c}`} rows={3} maxLength={4000} className={AREA_TEXTO} value={form[c]}
                onChange={e => setForm(f => ({ ...f, [c]: e.target.value }))} />
            </div>
          ))}
          {erro && <Alert variant="error">{erro}</Alert>}
          <Button type="submit" className="w-full" disabled={salvando}>
            {salvando ? <><Loader2 className="animate-spin" aria-hidden="true" /> Salvando…</> : 'Salvar nova versão'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

type Linha = { rotulo: string; texto: string }

const ultimaDaEscala = (avaliacoes: Avaliacao[], escalas: Escala[], codigo: string) =>
  avaliacoes
    .filter(a => !a.estornado_em && escalaCorrespondente(escalas, a)?.codigo === codigo)
    .sort((a, b) => (b.data ?? b.created_at ?? '').localeCompare(a.data ?? a.created_at ?? ''))[0]

/**
 * E4.4: o que a anamnese não repete, só para leitura e cada item com a
 * permissão da sua fonte (sem a permissão, a linha não aparece): grau e
 * Katz, Morse, alergias, medicação em uso e quedas registradas.
 */
export function ResumoDeLeitura({ residenteId }: { residenteId: string }) {
  const { pode, status } = usePermissoesOuPadrao()
  const pronto = status !== 'carregando' && status !== 'sem_provider'
  const { grau } = useContextoResidente(residenteId)
  const alergias = useAlergiasResidente(residenteId)
  const [linhas, setLinhas] = useState<Record<string, Linha>>({})
  const podeAvaliacoes = pronto && pode('avaliacoes:ler')
  const podePrescricoes = pronto && pode('prescricoes:ler')
  const podeIntercorrencias = pronto && pode('intercorrencias:ler')

  useEffect(() => {
    let ativo = true
    const por = (chave: string, linha: Linha | null) => {
      if (ativo) setLinhas(l => { const n = { ...l }; if (linha) n[chave] = linha; else delete n[chave]; return n })
    }
    if (podeAvaliacoes) {
      Promise.all([avaliacoesApi.listar(), avaliacoesApi.instrumentos()]).then(([todas, escalas]) => {
        const doResidente = todas.filter(a => a.residente_id === residenteId)
        for (const [codigo, rotulo] of [['katz', 'Katz'], ['morse', 'Morse']] as const) {
          const a = ultimaDaEscala(doResidente, escalas, codigo)
          por(codigo, {
            rotulo,
            texto: a ? [a.classificacao, a.pontuacao != null ? `${a.pontuacao} pontos` : null, a.data ? `em ${formatDate(a.data)}` : null]
              .filter(Boolean).join(' · ') : 'Não aplicada',
          })
        }
      }).catch(() => undefined)
    }
    if (podePrescricoes) {
      getPrescricoes(residenteId).then(ps => {
        const ativas = ps.filter(p => p.situacao === 'ativa').map(p => p.medicamento_snapshot?.nome).filter(Boolean)
        por('medicacao', { rotulo: 'Medicação em uso', texto: ativas.length ? ativas.join(', ') : 'Nenhuma prescrição ativa' })
      }).catch(() => undefined)
    }
    if (podeIntercorrencias) {
      getIntercorrencias({ residente_id: residenteId, limit: 100 }).then(is => {
        const quedas = is.filter(i => /queda/i.test(i.tipo ?? '') && !i.estornado_em)
        const ultima = quedas.map(i => i.ocorrido_em ?? '').sort().at(-1)
        por('quedas', {
          rotulo: 'Quedas registradas',
          texto: quedas.length ? `${quedas.length}${ultima ? ` · última em ${formatDate(ultima)}` : ''}` : 'Nenhuma',
        })
      }).catch(() => undefined)
    }
    return () => { ativo = false }
  }, [residenteId, podeAvaliacoes, podePrescricoes, podeIntercorrencias])

  const itens: Linha[] = []
  if (grau !== undefined) itens.push({ rotulo: 'Grau de dependência', texto: grau?.classificacao ?? 'Não definido' })
  for (const chave of ['katz', 'morse']) if (linhas[chave]) itens.push(linhas[chave])
  if (alergias.podeLer && alergias.ativas) {
    const nomes = alergias.ativas.filter(a => a.substancia).map(a => a.substancia)
    const nega = alergias.ativas.some(a => a.tipo === 'nenhuma_conhecida')
    itens.push({ rotulo: 'Alergias', texto: nomes.length ? nomes.join(', ') : nega ? 'Nega alergias conhecidas' : 'Nenhuma registrada' })
  }
  for (const chave of ['medicacao', 'quedas']) if (linhas[chave]) itens.push(linhas[chave])
  if (itens.length === 0) return null

  return (
    <div className="rounded-lg border border-border bg-muted/40 p-3" aria-label="Resumo de saúde para consulta">
      <p className="mb-2 text-xs font-medium text-muted-foreground">Para consulta (vem das avaliações, alergias, medicação e intercorrências):</p>
      <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
        {itens.map(l => (
          <div key={l.rotulo}><dt className="text-muted-foreground">{l.rotulo}</dt><dd className="font-medium text-foreground">{l.texto}</dd></div>
        ))}
      </dl>
    </div>
  )
}
