import { describe, expect, it } from 'vitest'
import {
  deCampoDataHora, formatarHora, formatarHoraDoItem, hojeLocal, horariosJaPassadosHoje, limitesDoDiaLocal, paraCampoDataHora,
  quandoPorExtenso,
} from '../lib/tempo'

// E1.1 (#371): a hora clínica não depende do fuso do navegador nem do processo.
// O instante 08:00 de Brasília é 11:00 UTC; 02:05 de Brasília é 05:05 UTC.
describe('base de tempo única (fuso da ILPI)', () => {
  it('dose das 08:00 aparece 08:00, qualquer que seja o fuso do navegador', () => {
    expect(formatarHora('2026-12-12T11:00:00Z')).toBe('08:00')
    expect(formatarHoraDoItem('2026-12-12T11:00:00Z', new Date('2026-12-12T12:00:00Z'))).toBe('08:00')
  })

  it('campo sugerido às 02:05 de Brasília vem 02:05 (não 05:05 UTC)', () => {
    const agora = new Date('2026-12-12T05:05:00Z')
    expect(paraCampoDataHora(agora)).toBe('2026-12-12T02:05')
    expect(deCampoDataHora('2026-12-12T02:05')?.toISOString()).toBe('2026-12-12T05:05:00.000Z')
  })

  it('madrugada: hoje é o dia local, não o dia UTC', () => {
    // 01:48 de 12/12 em Brasília = 04:48 UTC do mesmo dia; 23:30 de 11/12 em Brasília = 02:30 UTC de 12/12.
    expect(hojeLocal(new Date('2026-12-12T02:30:00Z'))).toBe('2026-12-11')
    expect(formatarHoraDoItem('2026-12-12T06:00:00Z', new Date('2026-12-12T04:48:00Z'))).toBe('03:00')
  })

  it('nomeia os horários de hoje que já passaram (E1.2)', () => {
    const agora = new Date('2026-12-12T04:13:00Z') // 01:13 em Brasília
    expect(horariosJaPassadosHoje(['04:00', '06:00', '14:00', '22:00'], agora)).toEqual([])
    expect(horariosJaPassadosHoje(['00:30', '01:00', '01:13', '08:00'], agora)).toEqual(['00:30', '01:00'])
  })

  it('valor inválido não vira instante', () => {
    expect(deCampoDataHora('')).toBeNull()
    expect(deCampoDataHora('12/12/2026 02:05')).toBeNull()
    expect(formatarHora(null)).toBe('—')
  })
})

describe('E3.4 (D62): "entregue em ... às ..."', () => {
  it('hoje diz só a hora; outro dia diz a data e a hora, sem "às 11/12/2026, 02:09"', () => {
    const agora = new Date('2026-12-12T15:00:00Z')
    expect(quandoPorExtenso('2026-12-12T11:00:00Z', agora)).toBe('às 08:00')
    expect(quandoPorExtenso('2026-12-11T05:09:00Z', agora)).toBe('em 11/12/2026 às 02:09')
  })
})

describe('revalidação 16/12: dia local da ILPI para a lista de doses', () => {
  it('às 02:00 de Brasília (05:00Z) o dia vai de 03:00Z a 02:59:59Z do dia seguinte, qualquer que seja o navegador', () => {
    const { inicio, fim } = limitesDoDiaLocal(new Date('2026-12-16T05:00:00Z'))
    expect(inicio.toISOString()).toBe('2026-12-16T03:00:00.000Z')
    expect(fim.toISOString()).toBe('2026-12-17T02:59:59.999Z')
  })
  it('às 23:30 de Brasília (02:30Z do dia seguinte) ainda é o mesmo dia local', () => {
    expect(limitesDoDiaLocal(new Date('2026-12-17T02:30:00Z')).inicio.toISOString()).toBe('2026-12-16T03:00:00.000Z')
  })
})
