import { formatarHora, horariosJaPassadosHoje } from '../../lib/tempo'

/**
 * E1.2 (#371): antes de ativar ou programar, nomeia cada horário de hoje que já
 * passou no agora local da ILPI. P3 (gerar como atrasado ou não gerar) está
 * pendente; até a decisão, esses horários de hoje não são gerados.
 */
export function AvisoHorariosPassados({ horarios, oQue, agora = new Date() }: {
  horarios: string[]
  /** "A dose" ou "O cuidado". */
  oQue: string
  agora?: Date
}) {
  const passados = horariosJaPassadosHoje(horarios, agora)
  if (!passados.length) return null
  return (
    <div role="status" aria-label="Horários de hoje que já passaram"
         className="rounded-card border border-alerta bg-alerta-soft p-2 text-sm text-alerta-forte">
      <p>Agora são {formatarHora(agora)} (horário da ILPI).</p>
      <ul className="list-disc pl-5">
        {passados.map(h => <li key={h}>{oQue} das {h} de hoje não será gerad{oQue.startsWith('A ') ? 'a' : 'o'}.</li>)}
      </ul>
    </div>
  )
}
