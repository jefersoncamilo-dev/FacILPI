import { cn } from '../../lib/utils'
import { alternarDetalhe, camposDoTipo, campoVisivel, type Detalhes } from '../../lib/cuidadoDetalhes'

/**
 * Sprint 6 (S6.2, #466): campos rápidos do cuidado, em chips grandes e opcionais.
 * Ficam antes do resultado (como o "Quanto comeu"), porque "Realizado" salva com um
 * toque. Tocar de novo desmarca. Sem tipo com campos, não aparece nada.
 */
export function CamposDetalhesCuidado({ tipo, valor, onChange }: {
  tipo?: string | null
  valor: Detalhes
  onChange: (proximo: Detalhes) => void
}) {
  const campos = camposDoTipo(tipo).filter(c => campoVisivel(c, valor))
  if (campos.length === 0) return null
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">Detalhes <span>(opcional)</span></p>
      {campos.map(campo => {
        const id = `detalhe-${campo.chave}`
        return (
          <div key={campo.chave} className="space-y-1">
            <div id={id} className="text-sm font-medium">{campo.rotulo}</div>
            <div className="flex flex-wrap gap-2" role="group" aria-labelledby={id}>
              {campo.opcoes.map(opcao => {
                const marcado = valor[campo.chave] === opcao.valor
                return (
                  <button
                    key={String(opcao.valor)}
                    type="button"
                    aria-pressed={marcado}
                    onClick={() => onChange(alternarDetalhe(tipo, valor, campo.chave, opcao.valor))}
                    className={cn(
                      'min-h-[48px] rounded-xl border-2 px-4 text-sm font-semibold transition-colors',
                      marcado ? 'border-primary bg-brand-soft text-primary' : 'border-border text-foreground hover:bg-muted',
                    )}
                  >
                    {opcao.rotulo}
                  </button>
                )
              })}
            </div>
          </div>
        )
      })}
    </div>
  )
}
