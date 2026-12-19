import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { RegistrarDose, instanteDoSos, type DoseParaRegistrar } from '../components/plantao/RegistrarDose'
import { deCampoDataHora, paraCampoDataHora } from '../lib/tempo'
import { api } from '../services/api'

/**
 * #481: o "Quando" do SOS vem preenchido com o minuto em que o diálogo abriu.
 * Intocado, o registro leva o instante do envio, mesmo que o diálogo fique
 * aberto mais de 60 s ou que o minuto vire no meio. Editado, vale a hora escolhida.
 * Só o Date é simulado: os timers do React e do Testing Library seguem reais.
 */

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn() } }
})
const mockPost = vi.mocked(api.post)

const ITEM: DoseParaRegistrar = {
  origem: 'medicacao', registro_id: '', residente_id: 'res-1', previsto_em: '', descricao: 'Dipirona',
  medicacao: { medicamento: 'Dipirona', dose: '1', unidade: 'cp', via: 'oral' },
  sos: { prescricao_id: 'p-sos', indicacao: 'Dor' },
} as DoseParaRegistrar

/** Abre o diálogo no instante `abertura` e devolve o diálogo. */
function abrir(abertura: Date) {
  vi.setSystemTime(abertura)
  render(<RegistrarDose item={ITEM} nomeResidente="Maria Sintética" onFechar={() => {}} onSalvo={() => {}} />)
  const dialogo = within(screen.getByRole('dialog', { name: 'Registrar dose se necessário' }))
  fireEvent.change(dialogo.getByLabelText('Motivo: por que agora (obrigatório)'), { target: { value: 'Queixa de dor' } })
  return dialogo
}

/** Confirma no instante `envio` e devolve o `ocorrido_em` enviado. */
async function confirmarEm(dialogo: ReturnType<typeof abrir>, envio: Date): Promise<string> {
  vi.setSystemTime(envio)
  fireEvent.click(dialogo.getByRole('button', { name: 'Confirmar' }))
  await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
  const [url, corpo] = mockPost.mock.calls[0] as [string, Record<string, unknown>]
  expect(url).toBe('/administracoes/sob-demanda')
  return corpo.ocorrido_em as string
}

describe('#481 — instante do registro SOS', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockPost.mockResolvedValue({ data: {} } as any)
    vi.useFakeTimers({ toFake: ['Date'] })
  })
  afterEach(() => { vi.useRealTimers() })

  it('campo intocado e envio mais de 60 s depois de abrir: vai o instante do envio', async () => {
    const abertura = new Date('2026-12-19T02:37:10.000Z')
    const dialogo = abrir(abertura)
    const campo = (dialogo.getByLabelText('Quando') as HTMLInputElement).value
    expect(campo).toBe(paraCampoDataHora(abertura))

    const envio = new Date('2026-12-19T02:39:25.400Z') // 135 s depois
    expect(await confirmarEm(dialogo, envio)).toBe(envio.toISOString())
  })

  it('virada de minuto (caso do CI do #477): abre 02:37:59.9, envia 02:38:00.3 → 02:38:00.3, nunca 02:37:00', async () => {
    const dialogo = abrir(new Date('2026-12-19T02:37:59.900Z'))
    const envio = new Date('2026-12-19T02:38:00.300Z')
    const enviado = await confirmarEm(dialogo, envio)
    expect(enviado).toBe(envio.toISOString())
    // Ativação às 02:37:59.299 (trace do CI): o registro não cai antes dela.
    expect(new Date(enviado).getTime()).toBeGreaterThan(new Date('2026-12-19T02:37:59.299Z').getTime())
  })

  it('campo editado: vale a hora escolhida, mesmo enviando minutos depois', async () => {
    const dialogo = abrir(new Date('2026-12-19T14:05:30.000Z'))
    const escolhida = paraCampoDataHora(new Date('2026-12-19T13:40:00.000Z'))
    fireEvent.change(dialogo.getByLabelText('Quando'), { target: { value: escolhida } })

    const enviado = await confirmarEm(dialogo, new Date('2026-12-19T14:07:10.000Z'))
    expect(enviado).toBe(deCampoDataHora(escolhida)!.toISOString())
  })

  it('campo editado para o minuto corrente: vale o instante do envio, com os segundos (#437)', async () => {
    const dialogo = abrir(new Date('2026-12-19T14:05:05.000Z'))
    fireEvent.change(dialogo.getByLabelText('Quando'), { target: { value: paraCampoDataHora(new Date('2026-12-19T14:05:00.000Z')) } })
    const envio = new Date('2026-12-19T14:05:40.000Z')
    expect(await confirmarEm(dialogo, envio)).toBe(envio.toISOString())
  })

  it('campo editado e esvaziado: pede a hora e não envia', async () => {
    const dialogo = abrir(new Date('2026-12-19T14:05:05.000Z'))
    fireEvent.change(dialogo.getByLabelText('Quando'), { target: { value: '' } })
    fireEvent.click(dialogo.getByRole('button', { name: 'Confirmar' }))
    expect(dialogo.getByRole('alert').textContent).toMatch(/Informe quando a dose foi dada/)
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('função pura: intocado ignora o campo; editado no futuro do minuto não vira "agora"', () => {
    const agora = new Date('2026-12-19T02:38:00.300Z')
    const campoDaAbertura = paraCampoDataHora(new Date('2026-12-19T02:37:00.000Z'))
    expect(instanteDoSos(campoDaAbertura, false, agora)).toBe(agora)
    expect(instanteDoSos(campoDaAbertura, true, agora).toISOString()).toBe(deCampoDataHora(campoDaAbertura)!.toISOString())
    const adiante = paraCampoDataHora(new Date('2026-12-19T02:39:00.000Z'))
    expect(instanteDoSos(adiante, true, agora).toISOString()).toBe(deCampoDataHora(adiante)!.toISOString())
  })
})
