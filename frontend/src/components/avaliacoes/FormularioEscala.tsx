import { useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '../ui/button'
import { cn } from '../../lib/utils'
import { previaEscala, type Escala, type RespostasEscala } from '../../services/avaliacoes'

const pontos = (n: number) => `${n} ${n === 1 ? 'ponto' : 'pontos'}`

/**
 * #355: perguntas de uma escala do catálogo. Uma opção por item, alvos de toque
 * grandes. No celular aparece um item por vez (com Anterior/Próxima); a partir
 * de `sm`, todos. A tela não grava pontuação: só as respostas vão ao servidor.
 */
export function FormularioEscala({ id, escala, respostas, aoMudar }: {
  /** Prefixo dos ids (único na tela). */
  id: string
  escala: Escala
  respostas: RespostasEscala
  aoMudar: (r: RespostasEscala) => void
}) {
  const [atual, setAtual] = useState(0)
  const total = escala.itens.length
  return (
    <div className="space-y-3">
      {escala.descricao && <p className="text-sm text-muted-foreground">{escala.descricao}</p>}
      <p className="text-sm font-medium text-foreground sm:hidden" aria-live="polite">
        Item {atual + 1} de {total}
      </p>
      {escala.itens.map((item, i) => (
        <fieldset key={item.codigo} className={cn('min-w-0 space-y-2', i !== atual && 'hidden sm:block')}>
          <legend className="mb-1 text-base font-semibold text-foreground">
            <span className="text-muted-foreground">{i + 1}. </span>{item.texto}
          </legend>
          <div className="grid grid-cols-1 gap-2">
            {item.opcoes.map(op => {
              const marcada = respostas[item.codigo] === op.codigo
              return (
                <label key={op.codigo}
                  className={cn(
                    'flex min-h-12 cursor-pointer items-center gap-3 rounded-lg border px-3 py-2 text-[16px] transition-colors',
                    marcada ? 'border-brand-strong bg-brand-soft' : 'border-input bg-card hover:bg-muted',
                  )}>
                  <input type="radio" className="size-5 shrink-0" name={`${id}-${item.codigo}`} value={op.codigo}
                    checked={marcada} onChange={() => aoMudar({ ...respostas, [item.codigo]: op.codigo })} />
                  <span className="min-w-0 flex-1 text-foreground">{op.texto}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{pontos(op.pontos)}</span>
                </label>
              )
            })}
          </div>
        </fieldset>
      ))}
      <div className="flex gap-2 sm:hidden">
        <Button type="button" variant="outline" className="flex-1" disabled={atual === 0} onClick={() => setAtual(atual - 1)}>
          <ChevronLeft aria-hidden="true" /> Anterior
        </Button>
        <Button type="button" variant="outline" className="flex-1" disabled={atual >= total - 1} onClick={() => setAtual(atual + 1)}>
          Próxima <ChevronRight aria-hidden="true" />
        </Button>
      </div>
      <PreviaEscala escala={escala} respostas={respostas} />
    </div>
  )
}

/** Prévia rotulada como prévia: o valor gravado é sempre o devolvido pelo servidor. */
export function PreviaEscala({ escala, respostas }: { escala: Escala; respostas: RespostasEscala }) {
  const p = previaEscala(escala, respostas)
  return (
    <section aria-label="Prévia do resultado" aria-live="polite" className="rounded-lg border border-dashed border-border bg-muted px-3 py-2 text-sm">
      {p.pontuacao === null ? (
        <p className="text-muted-foreground">
          Prévia: {p.respondidos} de {p.total} itens respondidos. O resultado aparece quando todos forem respondidos.
        </p>
      ) : (
        <>
          <p className="font-medium text-foreground">
            Prévia: {pontos(p.pontuacao)}{p.classificacao ? ` · ${p.classificacao}` : ''}
          </p>
          <p className="text-xs text-muted-foreground">O resultado oficial é calculado pelo sistema ao registrar.</p>
        </>
      )}
    </section>
  )
}
