import { useState } from 'react'
import { Loader2, ShieldAlert } from 'lucide-react'
import { formatDate, formatDateTime, mensagemDeErro } from '../../services/api'
import { usePermissoesOuPadrao } from '../../context/PermissoesContext'
import {
  registroViolenciaApi, rotuloTipoViolencia, TIPOS_VIOLENCIA, type RegistroViolencia as Registro, type TipoViolencia,
} from '../../services/registroViolencia'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Dialog, DialogContent } from '../ui/dialog'
import { Input, Label } from '../ui/input'

const AREA_TEXTO = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

/**
 * Pós-QA E4.5 (P23): registro restrito de violência ou negligência, separado
 * da anamnese. Só aparece para Serviço Social, Psicologia e RT (a matriz do
 * backend decide). Os registros só são buscados quando a pessoa pede, porque
 * cada leitura fica na auditoria.
 */
export function RegistroViolencia({ residenteId }: { residenteId: string }) {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status !== 'carregando' && status !== 'sem_provider' && pode('registro_violencia:ler')
  const podeRegistrar = pode('registro_violencia:registrar')
  const [itens, setItens] = useState<Registro[] | null>(null)
  const [carregando, setCarregando] = useState(false)
  const [erro, setErro] = useState('')
  const [novo, setNovo] = useState(false)
  const [estornando, setEstornando] = useState<Registro | null>(null)
  const [aviso, setAviso] = useState('')

  if (!podeLer) return null

  async function carregar() {
    setErro('')
    setCarregando(true)
    try {
      setItens(await registroViolenciaApi.listar(residenteId))
    } catch (e) {
      setErro(mensagemDeErro(e, 'Não foi possível abrir os registros.'))
    } finally {
      setCarregando(false)
    }
  }

  return (
    <section className="card space-y-3 border-alerta/40 p-4 md:col-span-2" aria-label="Registro restrito de violência ou negligência">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-titulo-cartao text-brand-ink">
          <ShieldAlert className="size-4 text-alerta-forte" aria-hidden="true" /> Registro restrito
        </h2>
        {podeRegistrar && (
          <Button variant="outline" onClick={() => { setAviso(''); setNovo(true) }}>Novo registro</Button>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        Violência ou negligência. Visível só para Serviço Social, Psicologia e RT; cada abertura fica registrada.
      </p>
      {aviso && <Alert variant="success">{aviso}</Alert>}
      {erro && <p role="alert" className="text-sm text-critico-texto">{erro}</p>}
      {itens === null ? (
        <Button variant="ghost" onClick={carregar} disabled={carregando}>
          {carregando ? <><Loader2 className="animate-spin" aria-hidden="true" /> Abrindo…</> : 'Ver registros'}
        </Button>
      ) : itens.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nenhum registro.</p>
      ) : (
        <ul className="space-y-2">
          {itens.map(r => (
            <li key={r.id} className="rounded-lg bg-muted px-3 py-2 text-sm">
              <p className={r.estornado_em ? 'font-medium text-muted-foreground line-through' : 'font-medium text-foreground'}>
                {rotuloTipoViolencia(r)}{r.ocorrido_em ? ` · ${formatDate(r.ocorrido_em)}` : ''}
              </p>
              <p className="whitespace-pre-wrap text-foreground">{r.observacao}</p>
              <p className="text-muted-foreground">
                {r.houve_denuncia ? `Houve denúncia ou registro${r.denuncia_detalhe ? `: ${r.denuncia_detalhe}` : ''}` : 'Sem denúncia ou registro'}
              </p>
              <p className="text-xs text-muted-foreground">{r.autor_nome} · {formatDateTime(r.created_at)}</p>
              {r.estornado_em ? (
                <p className="text-xs text-muted-foreground">Estornado em {formatDateTime(r.estornado_em)}: {r.motivo_estorno}</p>
              ) : podeRegistrar && r.pode_estornar && (
                <Button variant="ghost" size="sm" onClick={() => setEstornando(r)}>Estornar</Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {novo && (
        <NovoRegistro residenteId={residenteId} aoFechar={() => setNovo(false)}
          aoSalvar={() => { setNovo(false); setAviso('Registro salvo.'); void carregar() }} />
      )}
      {estornando && (
        <EstornarRegistro residenteId={residenteId} registro={estornando} aoFechar={() => setEstornando(null)}
          aoSalvar={() => { setEstornando(null); setAviso('Registro estornado.'); void carregar() }} />
      )}
    </section>
  )
}

function NovoRegistro({ residenteId, aoFechar, aoSalvar }: { residenteId: string; aoFechar: () => void; aoSalvar: () => void }) {
  const [tipo, setTipo] = useState<TipoViolencia>('fisica')
  const [tipoOutro, setTipoOutro] = useState('')
  const [ocorridoEm, setOcorridoEm] = useState('')
  const [denuncia, setDenuncia] = useState(false)
  const [detalhe, setDetalhe] = useState('')
  const [observacao, setObservacao] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    if (!observacao.trim()) { setErro('Escreva a observação.'); return }
    if (tipo === 'outra' && !tipoOutro.trim()) { setErro('Descreva o tipo.'); return }
    setSalvando(true)
    try {
      await registroViolenciaApi.registrar(residenteId, {
        tipo, tipo_outro: tipo === 'outra' ? tipoOutro.trim() : null, ocorrido_em: ocorridoEm || null,
        houve_denuncia: denuncia, denuncia_detalhe: denuncia ? detalhe.trim() || null : null, observacao: observacao.trim(),
      })
      aoSalvar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível salvar.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title="Novo registro restrito" description="Violência ou negligência. Não se edita depois; correção é estorno com motivo.">
        <form onSubmit={salvar} className="space-y-4">
          <fieldset className="space-y-1">
            <legend className="text-sm font-medium text-foreground">Tipo</legend>
            {TIPOS_VIOLENCIA.map(t => (
              <label key={t.valor} className="flex min-h-[44px] items-center gap-3 text-sm">
                <input type="radio" name="violencia-tipo" className="size-5" checked={tipo === t.valor} onChange={() => setTipo(t.valor)} />
                {t.rotulo}
              </label>
            ))}
          </fieldset>
          {tipo === 'outra' && (
            <div className="space-y-1">
              <Label htmlFor="violencia-outro">Qual</Label>
              <Input id="violencia-outro" maxLength={120} value={tipoOutro} onChange={e => setTipoOutro(e.target.value)} />
            </div>
          )}
          <div className="space-y-1">
            <Label htmlFor="violencia-data">Quando ocorreu (se souber)</Label>
            <Input id="violencia-data" type="date" value={ocorridoEm} onChange={e => setOcorridoEm(e.target.value)} />
          </div>
          <label className="flex min-h-[44px] items-center gap-3 text-sm">
            <input type="checkbox" className="size-5" checked={denuncia} onChange={e => setDenuncia(e.target.checked)} />
            Houve denúncia ou registro
          </label>
          {denuncia && (
            <div className="space-y-1">
              <Label htmlFor="violencia-denuncia">Onde ou qual (opcional)</Label>
              <Input id="violencia-denuncia" maxLength={500} value={detalhe} onChange={e => setDetalhe(e.target.value)} />
            </div>
          )}
          <div className="space-y-1">
            <Label htmlFor="violencia-obs">Observação</Label>
            <textarea id="violencia-obs" rows={4} maxLength={4000} className={AREA_TEXTO} value={observacao} onChange={e => setObservacao(e.target.value)} />
          </div>
          {erro && <Alert variant="error">{erro}</Alert>}
          <Button type="submit" className="w-full" disabled={salvando}>
            {salvando ? <><Loader2 className="animate-spin" aria-hidden="true" /> Salvando…</> : 'Salvar registro'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function EstornarRegistro({ residenteId, registro, aoFechar, aoSalvar }: {
  residenteId: string; registro: Registro; aoFechar: () => void; aoSalvar: () => void
}) {
  const [motivo, setMotivo] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    if (motivo.trim().length < 3) { setErro('Explique o motivo.'); return }
    setSalvando(true)
    try {
      await registroViolenciaApi.estornar(residenteId, registro.id, motivo.trim())
      aoSalvar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível estornar.'))
      setSalvando(false)
    }
  }

  return (
    <Dialog open onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title={`Estornar registro: ${rotuloTipoViolencia(registro)}`} description="O registro continua no histórico, marcado como estornado.">
        <form onSubmit={salvar} className="space-y-4">
          <div className="space-y-1">
            <Label htmlFor="violencia-motivo">Motivo</Label>
            <Input id="violencia-motivo" maxLength={500} value={motivo} onChange={e => setMotivo(e.target.value)} />
          </div>
          {erro && <Alert variant="error">{erro}</Alert>}
          <Button type="submit" variant="destructive" className="w-full" disabled={salvando}>Estornar</Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
