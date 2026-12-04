import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Button } from '../ui/button'
import { Label } from '../ui/input'
import { Alert } from '../ui/feedback'
import { mensagemDeErro } from '../../services/api'

const AREA = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'
const MOTIVO_MAX = 2000

/**
 * #339: registro clínico não é editado nem apagado. O estorno marca o registro
 * como corrigido, com o seu nome e o motivo; ele continua no histórico e no
 * prontuário. Quem estorna e a ILPI vêm da sessão no backend.
 */
export function EstornarRegistro({ id, rotulo, estornar, aoEstornar, aoCancelar }: {
  /** Prefixo dos ids do formulário (único na tela). */
  id: string
  /** "a avaliação", "a aferição"… */
  rotulo: string
  estornar: (motivo: string) => Promise<unknown>
  aoEstornar: () => void
  aoCancelar: () => void
}) {
  const [motivo, setMotivo] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function confirmar(e: React.FormEvent) {
    e.preventDefault()
    if (!motivo.trim()) return setErro('Informe o motivo do estorno.')
    setSalvando(true)
    setErro('')
    try {
      await estornar(motivo.trim())
      aoEstornar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível estornar.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <form onSubmit={confirmar} className="space-y-3 border-t border-border pt-3">
      <p className="text-sm text-foreground">
        Use quando {rotulo} foi registrada com erro. Ela não é apagada: continua no histórico marcada como estornada,
        com o seu nome e o motivo. Depois, registre o valor correto normalmente.
      </p>
      <div className="space-y-2">
        <Label htmlFor={`${id}-motivo`}>Motivo do estorno</Label>
        <textarea id={`${id}-motivo`} required rows={3} maxLength={MOTIVO_MAX} className={AREA}
          value={motivo} onChange={e => setMotivo(e.target.value)} />
      </div>
      {erro && <Alert variant="error">{erro}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="destructive" disabled={!motivo.trim() || salvando}>
          {salvando && <Loader2 className="animate-spin" aria-hidden="true" />} Estornar
        </Button>
        <Button type="button" variant="ghost" onClick={aoCancelar}>Cancelar</Button>
      </div>
    </form>
  )
}

/** Faixa mostrada no lugar das ações quando o registro já foi estornado. */
export function AvisoEstornado({ estornadoEm, motivo, formatar }: {
  estornadoEm: string | null | undefined
  motivo: string | null | undefined
  formatar: (iso: string | null | undefined) => string
}) {
  return (
    <Alert variant="warning">
      Estornado em {formatar(estornadoEm)}{motivo ? `. Motivo: ${motivo}` : ''}. Não vale como registro atual.
    </Alert>
  )
}
