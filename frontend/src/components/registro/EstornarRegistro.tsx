import { useState, type ReactNode } from 'react'
import { Loader2 } from 'lucide-react'
import { Button } from '../ui/button'
import { Label } from '../ui/input'
import { Alert } from '../ui/feedback'
import { mensagemDeErro } from '../../services/api'

const AREA = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'
const MOTIVO_MAX = 2000

/** Resultado da validação dos campos do substituto (mesmo formato dos `montarDados*`). */
export interface ResultadoSubstituto {
  erro: string | null
  dados: object | null
}

/**
 * #339: registro clínico não é editado nem apagado. O estorno marca o registro
 * como corrigido, com o seu nome e o motivo; ele continua no histórico e no
 * prontuário. Quem estorna e a ILPI vêm da sessão no backend.
 *
 * Com `substituto`, a pessoa pode registrar a versão correta no MESMO pedido
 * (depois do estorno não dá para anexá-la). Os campos chegam preenchidos com o
 * original; residente, ILPI, autor e a hora do fato vêm do original e da sessão.
 */
export function EstornarRegistro({ id, rotulo, estornar, aoEstornar, aoCancelar, substituto }: {
  /** Prefixo dos ids do formulário (único na tela). */
  id: string
  /** "a avaliação", "a aferição"… */
  rotulo: string
  estornar: (motivo: string, substituto?: object) => Promise<unknown>
  /** `comSubstituto`: a versão correta foi registrada junto. */
  aoEstornar: (comSubstituto: boolean) => void
  aoCancelar: () => void
  substituto?: {
    /** "a avaliação correta"… */
    rotulo: string
    /** Campos do módulo; chamam `aoMudar` a cada alteração (e ao montar). */
    campos: (aoMudar: (r: ResultadoSubstituto) => void) => ReactNode
  }
}) {
  const [motivo, setMotivo] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)
  const [comSubstituto, setComSubstituto] = useState(false)
  const [resultado, setResultado] = useState<ResultadoSubstituto>({ erro: null, dados: null })

  async function confirmar(e: React.FormEvent) {
    e.preventDefault()
    if (!motivo.trim()) return setErro('Informe o motivo do estorno.')
    if (comSubstituto && (resultado.erro || !resultado.dados)) {
      return setErro(resultado.erro ?? `Confira ${substituto?.rotulo ?? 'a versão correta'}.`)
    }
    setSalvando(true)
    setErro('')
    try {
      if (comSubstituto && resultado.dados) await estornar(motivo.trim(), resultado.dados)
      else await estornar(motivo.trim())
      aoEstornar(comSubstituto)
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
        com o seu nome e o motivo.{substituto ? '' : ' Depois, registre o valor correto normalmente.'}
      </p>
      <div className="space-y-2">
        <Label htmlFor={`${id}-motivo`}>Motivo do estorno</Label>
        <textarea id={`${id}-motivo`} required rows={3} maxLength={MOTIVO_MAX} className={AREA}
          value={motivo} onChange={e => setMotivo(e.target.value)} />
      </div>
      {substituto && (
        <div className="space-y-3">
          <label className="flex min-h-11 items-center gap-3 text-sm font-medium text-foreground">
            <input type="checkbox" className="size-5" checked={comSubstituto}
              onChange={e => { setComSubstituto(e.target.checked); setErro('') }} />
            Registrar também {substituto.rotulo}
          </label>
          {comSubstituto && (
            <fieldset className="space-y-3 rounded-lg border border-border p-3">
              <legend className="px-1 text-sm font-medium text-foreground">{substituto.rotulo[0].toUpperCase() + substituto.rotulo.slice(1)}</legend>
              <p className="text-xs text-muted-foreground">
                Correção do mesmo fato: os campos vêm preenchidos com o registro estornado. Altere só o que estava errado;
                o residente e a hora do fato continuam os do original.
              </p>
              {substituto.campos(setResultado)}
            </fieldset>
          )}
        </div>
      )}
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
export function AvisoEstornado({ estornadoEm, motivo, formatar, por }: {
  estornadoEm: string | null | undefined
  motivo: string | null | undefined
  formatar: (iso: string | null | undefined) => string
  /** #387 (E2.7, D6): quem estornou. */
  por?: string | null
}) {
  return (
    <Alert variant="warning">
      Estornado em {formatar(estornadoEm)}{por ? ` por ${por}` : ''}{motivo ? `. Motivo: ${motivo}` : ''}. Não vale como registro atual.
    </Alert>
  )
}

/** #387 (E2.7, D6): o registro corretivo aponta o original estornado. */
export function AvisoCorrecao({ quando }: { quando?: string | null }) {
  return <p className="text-xs text-textMuted">Corrige o registro{quando ? ` de ${quando}` : ''}, que foi estornado.</p>
}
