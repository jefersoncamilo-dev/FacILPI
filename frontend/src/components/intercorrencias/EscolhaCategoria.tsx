import { cn } from '../../lib/utils'
import { CATEGORIAS, type Categoria } from '../../services/intercorrencias'

/**
 * #438 (D1): escolha única da categoria da intercorrência, com alvos grandes
 * (duas colunas no celular, três a partir de `sm`). Mesma escolha no registro e
 * no substituto do estorno.
 */
export function EscolhaCategoria({ id, valor, aoMudar }: {
  /** Prefixo único (o `name` do grupo de rádios). */
  id: string
  valor: Categoria | ''
  aoMudar: (c: Categoria) => void
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">Categoria</legend>
      <div role="radiogroup" aria-label="Categoria da intercorrência" className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {CATEGORIAS.map(c => (
          <label key={c.value} className={cn(
            'flex min-h-12 cursor-pointer items-center gap-2 rounded-card border p-3 text-sm font-medium',
            valor === c.value ? 'border-primary bg-primary/10 text-primary' : 'border-border')}>
            <input type="radio" name={`${id}-categoria`} value={c.value} className="size-4 shrink-0 accent-primary"
              checked={valor === c.value} onChange={() => aoMudar(c.value)} />
            {c.label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}
