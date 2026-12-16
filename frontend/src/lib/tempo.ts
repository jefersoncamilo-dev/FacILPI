/**
 * Base de tempo única do frontend (pós-QA E1.1, #371).
 *
 * Instantes chegam do backend em UTC. Toda hora clínica (dose às 08:00, banho às
 * 09:00, campo de data e hora sugerido) é mostrada e interpretada no fuso da
 * ILPI, nunca no fuso do navegador. Nenhuma tela formata hora por conta própria.
 *
 * P1 (fuso único ou por ILPI) está pendente: o fuso é lido deste ponto único,
 * com o padrão `America/Sao_Paulo`. `definirFusoIlpi` existe para quando a
 * sessão passar a informar o fuso da ILPI.
 */
export const FUSO_PADRAO = 'America/Sao_Paulo'

let fusoAtual = FUSO_PADRAO

export function fusoIlpi(): string {
  return fusoAtual
}

export function definirFusoIlpi(fuso?: string | null) {
  if (!fuso) { fusoAtual = FUSO_PADRAO; return }
  try {
    new Intl.DateTimeFormat('pt-BR', { timeZone: fuso })
    fusoAtual = fuso
  } catch {
    fusoAtual = FUSO_PADRAO
  }
}

type Partes = { ano: number; mes: number; dia: number; hora: number; minuto: number }

function partes(instante: Date, fuso = fusoAtual): Partes {
  const p = new Intl.DateTimeFormat('en-CA', {
    timeZone: fuso, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(instante)
  const v = (t: string) => Number(p.find(x => x.type === t)?.value)
  return { ano: v('year'), mes: v('month'), dia: v('day'), hora: v('hour') % 24, minuto: v('minute') }
}

const dois = (n: number) => String(n).padStart(2, '0')

function paraData(valor: string | Date | number): Date | null {
  const d = valor instanceof Date ? valor : new Date(valor)
  return Number.isNaN(d.getTime()) ? null : d
}

/** "08:00" na hora local da ILPI. */
export function formatarHora(valor?: string | Date | number | null): string {
  const d = valor == null ? null : paraData(valor)
  if (!d) return '—'
  const p = partes(d)
  return `${dois(p.hora)}:${dois(p.minuto)}`
}

/** "12/12/2026, 08:00" na hora local da ILPI. */
export function formatarDataHora(valor?: string | Date | number | null): string {
  const d = valor == null ? null : paraData(valor)
  if (!d) return '—'
  return new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short', timeZone: fusoAtual }).format(d)
}

/** "12/12" na data local da ILPI. */
export function formatarDiaMes(valor?: string | Date | number | null): string {
  const d = valor == null ? null : paraData(valor)
  if (!d) return '—'
  const p = partes(d)
  return `${dois(p.dia)}/${dois(p.mes)}`
}

/** "YYYY-MM-DD" do dia local da ILPI em que o instante cai. */
export function diaLocal(valor: string | Date | number = new Date()): string {
  const d = paraData(valor) ?? new Date()
  const p = partes(d)
  return `${p.ano}-${dois(p.mes)}-${dois(p.dia)}`
}

/** Hoje (YYYY-MM-DD) no fuso da ILPI. */
export function hojeLocal(agora: Date = new Date()): string {
  return diaLocal(agora)
}

/** Os dois instantes caem no mesmo dia local da ILPI? */
export function mesmoDiaLocal(a: string | Date | number, b: string | Date | number): boolean {
  return diaLocal(a) === diaLocal(b)
}

/** Hora do item; fora de hoje (local), com o dia: "08:00" ou "13/12 08:00". */
export function formatarHoraDoItem(valor?: string | Date | number | null, agora: Date = new Date()): string {
  const d = valor == null ? null : paraData(valor)
  if (!d) return '—'
  return mesmoDiaLocal(d, agora) ? formatarHora(d) : `${formatarDiaMes(d)} ${formatarHora(d)}`
}

/** `YYYY-MM-DDTHH:mm` (valor de `datetime-local`) com a hora local da ILPI. */
export function paraCampoDataHora(instante: Date = new Date()): string {
  const p = partes(instante)
  return `${p.ano}-${dois(p.mes)}-${dois(p.dia)}T${dois(p.hora)}:${dois(p.minuto)}`
}

function offsetMinutos(instante: Date, fuso = fusoAtual): number {
  const nome = new Intl.DateTimeFormat('en-US', { timeZone: fuso, timeZoneName: 'longOffset' })
    .formatToParts(instante).find(p => p.type === 'timeZoneName')?.value
  const m = nome?.match(/GMT([+-])(\d{2}):(\d{2})/)
  if (!m) return 0
  return (m[1] === '-' ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3]))
}

/** Instante (Date) de uma data e hora locais da ILPI ("YYYY-MM-DD", "HH:mm"). */
export function instanteLocal(data: string, hora = '00:00'): Date | null {
  const md = data.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  const mh = hora.match(/^(\d{2}):(\d{2})(?::(\d{2}))?$/)
  if (!md || !mh) return null
  const local = Date.UTC(Number(md[1]), Number(md[2]) - 1, Number(md[3]), Number(mh[1]), Number(mh[2]), Number(mh[3] ?? 0))
  // Duas passagens: a segunda corrige o deslocamento em dia de transição de fuso.
  const aproximado = local - offsetMinutos(new Date(local)) * 60_000
  return new Date(local - offsetMinutos(new Date(aproximado)) * 60_000)
}

/**
 * Revalidação 16/12: [início, fim] do dia local da ILPI em que `dia` cai. O dia
 * do navegador (UTC na homologação) deslocava a lista de doses do dia.
 */
export function limitesDoDiaLocal(dia: Date = new Date()): { inicio: Date; fim: Date } {
  const data = diaLocal(dia)
  const inicio = instanteLocal(data) ?? dia
  const [ano, mes, d] = data.split('-').map(Number)
  const amanha = new Date(Date.UTC(ano, mes - 1, d + 1)).toISOString().slice(0, 10)
  const fim = new Date((instanteLocal(amanha) ?? new Date(inicio.getTime() + 86_400_000)).getTime() - 1)
  return { inicio, fim }
}

/** Lê um valor de `datetime-local` como hora local da ILPI; null se inválido. */
export function deCampoDataHora(valor: string): Date | null {
  // Instante com fuso explícito (Z ou ±hh:mm) já é absoluto: não reinterpreta.
  if (/T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/.test(valor.trim())) {
    const d = new Date(valor.trim())
    return Number.isNaN(d.getTime()) ? null : d
  }
  const m = valor.trim().match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}(?::\d{2})?)$/)
  return m ? instanteLocal(m[1], m[2]) : null
}

/** Horários "HH:mm" de hoje que já passaram no agora local da ILPI (E1.2). */
export function horariosJaPassadosHoje(horarios: string[], agora: Date = new Date()): string[] {
  const agoraHM = formatarHora(agora)
  return horarios.filter(h => /^\d{2}:\d{2}$/.test(h) && h < agoraHM).sort()
}

/** "às 08:00" hoje; "em 11/12/2026 às 02:09" em outro dia (E3.4, D62). */
export function quandoPorExtenso(valor?: string | Date | number | null, agora: Date = new Date()): string {
  const d = valor == null ? null : paraData(valor)
  if (!d) return '—'
  if (mesmoDiaLocal(d, agora)) return `às ${formatarHora(d)}`
  const p = partes(d)
  return `em ${dois(p.dia)}/${dois(p.mes)}/${p.ano} às ${formatarHora(d)}`
}
