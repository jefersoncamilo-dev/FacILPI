import { useState, type FormEvent } from 'react'
import { TriangleAlert } from 'lucide-react'
import { formatDateTime, mensagemDeErro } from '../../services/api'
import {
  GRAVIDADES_ALERGIA,
  TIPOS_ALERGIA,
  inativarAlergia,
  registrarAlergia,
  rotuloGravidade,
  type Alergia,
  type GravidadeAlergia,
  type TipoAlergia,
} from '../../services/alergias'
import { Button } from '../ui/button'
import { Input, Label } from '../ui/input'
import { Alert, Badge } from '../ui/feedback'

const FORM_VAZIO = { tipo: 'medicamento' as Exclude<TipoAlergia, 'nenhuma_conhecida'>, substancia: '', gravidade: '' as GravidadeAlergia | '', reacao: '' }

/**
 * #344: alergias estruturadas do residente (fonte oficial). Sem edição: corrigir =
 * inativar com motivo e registrar de novo. "Nega alergias conhecidas" é um
 * registro explícito; sem registro ativo, a tela diz "não informado".
 * O texto antigo do cadastro aparece separado, como anotação não estruturada.
 */
/** E1.7 (#374): quem registrou e quando. */
function autoria(a: Alergia): string {
  const quando = a.created_at ? formatDateTime(a.created_at) : 'data não informada'
  return a.autor_nome ? `Registrado por ${a.autor_nome} em ${quando}` : `Registrado em ${quando}`
}

export function AlergiasResidente({
  residenteId,
  todas,
  erro,
  legado,
  podeRegistrar,
  podeInativar,
  aoMudar,
}: {
  residenteId: string
  todas: Alergia[] | undefined
  erro: boolean
  legado?: string | null
  podeRegistrar: boolean
  podeInativar: boolean
  aoMudar: () => void
}) {
  const [form, setForm] = useState(FORM_VAZIO)
  const [salvando, setSalvando] = useState(false)
  const [mensagem, setMensagem] = useState<{ tipo: 'success' | 'error'; texto: string } | null>(null)
  const [inativando, setInativando] = useState<string | null>(null)
  const [motivo, setMotivo] = useState('')
  const [verHistorico, setVerHistorico] = useState(false)

  const ativas = todas?.filter(a => a.ativa) ?? []
  const inativas = todas?.filter(a => !a.ativa) ?? []
  const nega = ativas.find(a => a.tipo === 'nenhuma_conhecida')
  const alergias = ativas.filter(a => a.tipo !== 'nenhuma_conhecida')
  const textoLegado = legado?.trim()

  async function executar(promessa: Promise<unknown>, sucesso: string) {
    setSalvando(true)
    setMensagem(null)
    try {
      await promessa
      setMensagem({ tipo: 'success', texto: sucesso })
      aoMudar()
      return true
    } catch (e) {
      setMensagem({ tipo: 'error', texto: mensagemDeErro(e, 'Não foi possível salvar. Tente novamente.') })
      return false
    } finally {
      setSalvando(false)
    }
  }

  async function registrar(e: FormEvent) {
    e.preventDefault()
    if (!form.gravidade) return
    const ok = await executar(registrarAlergia({
      residente_id: residenteId,
      tipo: form.tipo,
      substancia: form.substancia.trim(),
      gravidade: form.gravidade,
      reacao: form.reacao.trim() || undefined,
    }), 'Alergia registrada.')
    if (ok) setForm(FORM_VAZIO)
  }

  async function confirmarInativacao(e: FormEvent) {
    e.preventDefault()
    if (!inativando || !motivo.trim()) return
    const ok = await executar(inativarAlergia(inativando, motivo.trim()), 'Registro inativado. O histórico foi mantido.')
    if (ok) { setInativando(null); setMotivo('') }
  }

  function botaoInativar(a: Alergia) {
    if (!podeInativar) return null
    return (
      <Button type="button" variant="outline" size="sm" onClick={() => { setInativando(a.id); setMotivo('') }}
              aria-label={`Inativar ${a.substancia ?? 'nega alergias conhecidas'}`}>
        Inativar
      </Button>
    )
  }

  function formInativacao(a: Alergia) {
    if (inativando !== a.id) return null
    return (
      <form onSubmit={confirmarInativacao} className="mt-2 space-y-2">
        <Label htmlFor={`motivo-${a.id}`}>Motivo da inativação</Label>
        <Input id={`motivo-${a.id}`} required value={motivo} onChange={e => setMotivo(e.target.value)}
               placeholder="Ex.: registrada no residente errado" />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" size="sm" disabled={salvando || !motivo.trim()}>Confirmar inativação</Button>
          <Button type="button" size="sm" variant="outline" onClick={() => setInativando(null)}>Cancelar</Button>
        </div>
      </form>
    )
  }

  return (
    <section aria-labelledby="alergias-titulo" className="card space-y-3 p-4">
      <h2 id="alergias-titulo" className="font-display text-titulo-secao text-brand-ink">Alergias</h2>

      {mensagem && <Alert variant={mensagem.tipo}>{mensagem.texto}</Alert>}
      {erro && <Alert variant="error">Não foi possível carregar as alergias agora.</Alert>}

      {textoLegado && (
        <Alert variant="warning" title="Anotação anterior (texto livre, não estruturada)">
          <p>{textoLegado}</p>
          <p className="mt-1 text-xs">Registre cada alergia abaixo para que ela conte na conferência da prescrição.</p>
        </Alert>
      )}

      {todas !== undefined && (
        <ul className="space-y-2" aria-label="Alergias ativas">
          {nega && (
            <li className="rounded-lg border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">Nega alergias conhecidas</span>
                {botaoInativar(nega)}
              </div>
              <p className="text-xs text-muted-foreground">{autoria(nega)}</p>
              {formInativacao(nega)}
            </li>
          )}
          {alergias.map(a => (
            <li key={a.id} className="rounded-lg border border-critico/20 bg-critico-soft p-3 text-critico-texto">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="flex min-w-0 items-center gap-2 font-semibold">
                  <TriangleAlert className="size-4 shrink-0" aria-hidden="true" />
                  <span className="wrap-break-word">{a.substancia}</span>
                </span>
                <span className="flex items-center gap-2">
                  <Badge variant={a.gravidade === 'grave' ? 'danger' : 'warning'}>{rotuloGravidade(a.gravidade)}</Badge>
                  {botaoInativar(a)}
                </span>
              </div>
              <p className="text-xs">
                {TIPOS_ALERGIA.find(t => t.value === a.tipo)?.label}
                {a.reacao ? ` · Reação: ${a.reacao}` : ''}
              </p>
              <p className="text-xs">{autoria(a)}</p>
              {formInativacao(a)}
            </li>
          ))}
          {!nega && alergias.length === 0 && (
            <li className="text-sm text-muted-foreground">Alergias não informadas.</li>
          )}
        </ul>
      )}

      {podeRegistrar && todas !== undefined && !nega && (
        <form onSubmit={registrar} className="space-y-3 rounded-lg border p-3" aria-label="Registrar alergia">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="alergia-tipo">Tipo</Label>
              <select id="alergia-tipo" className="input w-full" value={form.tipo}
                      onChange={e => setForm(f => ({ ...f, tipo: e.target.value as typeof f.tipo }))}>
                {TIPOS_ALERGIA.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="alergia-substancia">Substância</Label>
              <Input id="alergia-substancia" required maxLength={255} value={form.substancia}
                     placeholder="Ex.: dipirona" onChange={e => setForm(f => ({ ...f, substancia: e.target.value }))} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="alergia-gravidade">Gravidade</Label>
              <select id="alergia-gravidade" className="input w-full" required value={form.gravidade}
                      onChange={e => setForm(f => ({ ...f, gravidade: e.target.value as GravidadeAlergia }))}>
                <option value="">Selecione</option>
                {GRAVIDADES_ALERGIA.map(g => <option key={g.value} value={g.value}>{g.label}</option>)}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="alergia-reacao">Reação (opcional)</Label>
              <Input id="alergia-reacao" value={form.reacao} placeholder="Ex.: placas na pele"
                     onChange={e => setForm(f => ({ ...f, reacao: e.target.value }))} />
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={salvando || !form.substancia.trim() || !form.gravidade}>Registrar alergia</Button>
            {alergias.length === 0 && (
              <Button type="button" variant="outline" disabled={salvando}
                      onClick={() => executar(registrarAlergia({ residente_id: residenteId, tipo: 'nenhuma_conhecida' }),
                                              'Registrado: nega alergias conhecidas.')}>
                Nega alergias conhecidas
              </Button>
            )}
          </div>
        </form>
      )}

      {inativas.length > 0 && (
        <div>
          <Button type="button" variant="ghost" size="sm" onClick={() => setVerHistorico(v => !v)} aria-expanded={verHistorico}>
            {verHistorico ? 'Ocultar histórico' : `Ver histórico (${inativas.length})`}
          </Button>
          {verHistorico && (
            <ul className="mt-2 space-y-2 text-sm text-muted-foreground" aria-label="Alergias inativadas">
              {inativas.map(a => (
                <li key={a.id} className="rounded-lg border p-2">
                  <span className="line-through">{a.tipo === 'nenhuma_conhecida' ? 'Nega alergias conhecidas' : a.substancia}</span>
                  {' '}· inativada em {formatDateTime(a.inativada_em)} · Motivo: {a.motivo_inativacao}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
