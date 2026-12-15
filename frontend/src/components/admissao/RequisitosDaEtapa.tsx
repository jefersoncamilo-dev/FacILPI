import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { BedDouble, CheckCircle2, CircleDashed, Info, Loader2 } from 'lucide-react'
import { usePermissoes } from '../../context/PermissoesContext'
import { mensagemDeErro } from '../../services/api'
import type { Admissao, VerificacaoPendencias } from '../../services/admissoes'
import { estadoDoLeito, leitosApi, nomeDoLeito, type Leito } from '../../services/leitos'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Label } from '../ui/input'
import { FamiliaresResidente } from '../prontuario/FamiliaresResidente'
import { RepresentacaoLegal } from '../prontuario/RepresentacaoLegal'
import { AnamneseSocial } from '../prontuario/AnamneseSocial'

/**
 * Pós-QA E4.2 (D1, D2, D9, D16; P19): o que a etapa exige, item por item, com
 * o que já está feito. Os requisitos vêm do backend (Configurações da ILPI +
 * requisitos do próprio processo); sem configuração, a tela diz isso em vez
 * de "Nenhuma pendência". O processo não copia as fontes: aplica-se a escala
 * em Avaliações e aloca-se o leito pela mesma API de Quartos e leitos.
 */
export function RequisitosDaEtapa({ admissao: a, verificacao: v, aoMudar }: {
  admissao: Admissao
  verificacao: VerificacaoPendencias
  aoMudar: () => void
}) {
  if (a.situacao === 'triagem') return <Triagem residenteId={a.residente_id} v={v} aoMudar={aoMudar} />
  if (a.situacao === 'documentacao') return <Documentacao v={v} residenteId={a.residente_id} />
  if (a.situacao === 'avaliacoes') return <Avaliacoes v={v} residenteId={a.residente_id} />
  if (a.situacao === 'quarto_leito') return <QuartoLeito v={v} residenteId={a.residente_id} aoMudar={aoMudar} />
  return null
}

/**
 * E4.3/E4.4: na triagem, responsável, representação legal e anamnese social
 * são registrados aqui mesmo, nos mesmos cartões da ficha (uma fonte só).
 * P21: a anamnese que falta é aviso, não trava a etapa nem a conclusão.
 */
function Triagem({ residenteId, v, aoMudar }: { residenteId: string; v: VerificacaoPendencias; aoMudar: () => void }) {
  const semAnamnese = v.avisos?.some(x => x.codigo === 'anamnese_social_pendente')
  return (
    <div className="space-y-4">
      {semAnamnese && (
        <Alert variant="info">Anamnese social ainda não registrada. Ela não impede seguir a admissão.</Alert>
      )}
      <FamiliaresResidente residenteId={residenteId} />
      <RepresentacaoLegal residenteId={residenteId} />
      <AnamneseSocial residenteId={residenteId} comResumo={false} aoMudar={aoMudar} />
    </div>
  )
}

function Item({ feito, children }: { feito: boolean; children: React.ReactNode }) {
  return (
    <li className="flex min-h-[44px] items-center gap-2.5 text-sm">
      {feito
        ? <CheckCircle2 className="size-4 shrink-0 text-primary" aria-hidden="true" />
        : <CircleDashed className="size-4 shrink-0 text-alerta-forte" aria-hidden="true" />}
      <span className="sr-only">{feito ? 'Cumprido:' : 'Falta:'}</span>
      <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">{children}</div>
    </li>
  )
}

function SemConfiguracao({ oque }: { oque: string }) {
  return (
    <p className="flex items-start gap-2 rounded-lg bg-muted px-3 py-2 text-sm text-muted-foreground">
      <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>A instituição ainda não definiu {oque} exigidos na admissão. O Gestor define em Configurações.</span>
    </p>
  )
}

function Documentacao({ v, residenteId }: { v: VerificacaoPendencias; residenteId: string }) {
  const exigidos = v.configuracao?.documentos_obrigatorios ?? []
  const normal = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()
  return (
    <section aria-label="Documentos exigidos" className="space-y-2">
      <h3 className="text-sm font-semibold text-foreground">Documentos exigidos</h3>
      {exigidos.length === 0 ? <SemConfiguracao oque="os documentos" /> : (
        <ul className="divide-y divide-border">
          {exigidos.map(tipo => {
            const docs = v.documentos.filter(d => normal(d.tipo) === normal(tipo))
            const validado = docs.some(d => d.situacao === 'validado')
            return (
              <Item key={tipo} feito={validado}>
                <span className="font-medium text-foreground">{tipo}</span>
                <span className="text-xs text-muted-foreground">{validado ? 'Validado' : docs.length ? 'Aguardando validação' : 'Não cadastrado'}</span>
              </Item>
            )
          })}
        </ul>
      )}
      <Link to={`/documentos?${new URLSearchParams({ residente: residenteId })}`} className="inline-flex min-h-[44px] items-center text-sm font-semibold text-primary hover:underline">
        Abrir os documentos do residente
      </Link>
    </section>
  )
}

function Avaliacoes({ v, residenteId }: { v: VerificacaoPendencias; residenteId: string }) {
  const { pode } = usePermissoes()
  const grauExigido = v.configuracao?.grau_obrigatorio ?? false
  const nada = v.avaliacoes_requeridas.length === 0 && !grauExigido
  return (
    <section aria-label="Avaliações exigidas" className="space-y-2">
      <h3 className="text-sm font-semibold text-foreground">Avaliações exigidas</h3>
      {nada && !v.configuracao?.definida ? <SemConfiguracao oque="as escalas" /> : (
        <ul className="divide-y divide-border">
          {v.avaliacoes_requeridas.map(r => {
            const nome = [r.instrumento, r.tipo].filter(Boolean)[0] as string
            const q = new URLSearchParams({ residente: residenteId, novo: '1', tipo: r.tipo })
            if (r.instrumento) q.set('instrumento', r.instrumento)
            return (
              <Item key={`${r.tipo}-${r.instrumento ?? ''}`} feito={r.cumprido}>
                <span className="font-medium text-foreground">{nome}</span>
                {r.cumprido ? <span className="text-xs text-muted-foreground">Aplicada</span>
                  : pode('avaliacoes:criar') ? (
                    <Button asChild variant="outline" size="sm"><Link to={`/avaliacoes?${q}`}>Aplicar {nome}</Link></Button>
                  ) : <span className="text-xs text-muted-foreground">Ainda não aplicada</span>}
              </Item>
            )
          })}
          <Item feito={!!v.grau}>
            <span className="font-medium text-foreground">
              Grau de dependência{v.grau ? `: ${v.grau.classificacao}` : grauExigido ? ' (exigido)' : ''}
            </span>
            {v.grau ? <span className="text-xs text-muted-foreground">Confirmado</span>
              : pode('grau_dependencia:criar') ? (
                <Button asChild variant="outline" size="sm"><Link to={`/avaliacoes?${new URLSearchParams({ residente: residenteId })}`}>Confirmar grau</Link></Button>
              ) : <span className="text-xs text-muted-foreground">A RT confirma a partir da Katz</span>}
          </Item>
        </ul>
      )}
    </section>
  )
}

function QuartoLeito({ v, residenteId, aoMudar }: { v: VerificacaoPendencias; residenteId: string; aoMudar: () => void }) {
  const { pode } = usePermissoes()
  const atual = v.leitos?.[0]
  const podeAlocar = pode('quartos_leitos:atualizar') && pode('quartos_leitos:ler')
  const [livres, setLivres] = useState<Leito[] | null>(null)
  const [escolhido, setEscolhido] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    if (atual || !podeAlocar) return
    leitosApi.listar()
      .then(todos => setLivres(todos.filter(l => estadoDoLeito(l) === 'livre').sort((x, y) => nomeDoLeito(x).localeCompare(nomeDoLeito(y)))))
      .catch(e => setErro(mensagemDeErro(e, 'Não foi possível carregar os leitos.')))
  }, [atual, podeAlocar])

  async function alocar(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    setSalvando(true)
    try {
      await leitosApi.alocar(escolhido, residenteId)
      aoMudar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível alocar o leito.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <section aria-label="Leito do residente" className="space-y-2">
      <h3 className="text-sm font-semibold text-foreground">Leito</h3>
      {atual ? (
        <p className="flex items-center gap-2 text-sm text-foreground">
          <BedDouble className="size-4 text-primary" aria-hidden="true" />
          <span>{atual.unidade ? `${atual.unidade} · ` : ''}{nomeDoLeito(atual)}</span>
        </p>
      ) : !podeAlocar ? (
        <p className="text-sm text-muted-foreground">Nenhum leito alocado ainda. A alocação é feita em Quartos e leitos.</p>
      ) : livres === null && !erro ? (
        <p className="text-sm text-muted-foreground">Carregando leitos livres…</p>
      ) : livres && livres.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nenhum leito livre. Libere ou cadastre um leito em Quartos e leitos.</p>
      ) : livres ? (
        <form onSubmit={alocar} className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <div className="flex-1 space-y-1">
            <Label htmlFor="admissao-leito">Escolher leito livre</Label>
            <select id="admissao-leito" required value={escolhido} onChange={e => setEscolhido(e.target.value)}
              className="flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40">
              <option value="" disabled>Selecione…</option>
              {livres.map(l => <option key={l.id} value={l.id}>{l.unidade ? `${l.unidade} · ` : ''}{nomeDoLeito(l)}</option>)}
            </select>
          </div>
          <Button type="submit" disabled={!escolhido || salvando}>
            {salvando && <Loader2 className="animate-spin" aria-hidden="true" />} Alocar leito
          </Button>
        </form>
      ) : null}
      {erro && <Alert variant="error">{erro}</Alert>}
    </section>
  )
}
