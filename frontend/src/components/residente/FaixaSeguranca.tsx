import { TriangleAlert } from 'lucide-react'
import type { Alergia } from '../../services/alergias'
import type { GrauNaTela } from '../../lib/grau'
import { SeloGrau } from './SeloGrau'

/** Alergias ativas de gravidade "grave", na ordem recebida (E1.7, #374). */
export function alergiasGraves(ativas: Alergia[] | undefined): Alergia[] {
  return (ativas ?? []).filter(a => a.ativa !== false && a.gravidade === 'grave' && a.substancia)
}

/**
 * E1.7 (#374): faixa de segurança do residente — alergias graves e grau oficial.
 * Mesmo conteúdo onde quer que a residente apareça (Emergência, Resumo):
 * lê as fontes oficiais (alergias estruturadas e graus-dependencia) recebidas
 * do chamador. `undefined` = sem permissão ou não consultado: a faixa não
 * afirma nada sobre aquilo que a pessoa não pode ver.
 */
export function FaixaSeguranca({
  alergias,
  grau,
  carregando = false,
  erro = false,
}: {
  /** Alergias ATIVAS do residente; undefined = sem `alergias:ler`. */
  alergias?: Alergia[]
  /** Grau oficial; undefined = sem `grau_dependencia:ler` (não mostra). */
  grau?: GrauNaTela
  carregando?: boolean
  /** Falha ao ler as alergias: nunca vira "nenhuma registrada". */
  erro?: boolean
}) {
  const graves = alergiasGraves(alergias)
  const nega = alergias?.some(a => a.tipo === 'nenhuma_conhecida') ?? false
  const outras = (alergias ?? []).filter(a => a.substancia && a.gravidade !== 'grave').map(a => a.substancia)
  if (alergias === undefined && grau === undefined) return null

  return (
    <section aria-label="Segurança do residente" className="space-y-2">
      {grau !== undefined && <SeloGrau classificacao={grau} semGrau tamanho="medio" />}
      {alergias !== undefined && (
        erro ? <p role="alert" className="text-sm font-medium text-critico-texto">Não foi possível carregar as alergias. Confira no prontuário.</p>
          : carregando ? <p className="text-sm text-muted-foreground">Carregando alergias…</p>
          : graves.length > 0 ? (
            <ul className="space-y-1 rounded-lg border border-critico/30 bg-critico-soft p-3">
              {graves.map(a => (
                <li key={a.id} className="flex gap-2 text-sm font-semibold text-critico-texto">
                  <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                  <span>Alergia grave: {a.substancia}</span>
                </li>
              ))}
              {outras.length > 0 && <li className="pl-6 text-sm text-critico-texto">Outras alergias: {outras.join(', ')}</li>}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">
              {nega ? 'Nega alergias conhecidas.'
                : outras.length > 0 ? `Sem alergia grave. Outras alergias: ${outras.join(', ')}.`
                : 'Alergias: nenhuma registrada.'}
            </p>
          )
      )}
    </section>
  )
}
