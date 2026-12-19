import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RegistrarCuidado } from '../components/plantao/RegistrarCuidado'
import { api } from '../services/api'
import type { PlantaoItem } from '../services/plantao'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})

const permissoes = { atuais: [] as string[] }
vi.mock('../context/PermissoesContext', async () => {
  const actual = await vi.importActual<typeof import('../context/PermissoesContext')>('../context/PermissoesContext')
  return { ...actual, usePermissoesOuPadrao: () => ({ status: 'ok', pode: (c?: string) => !c || permissoes.atuais.includes(c) }) }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

const HIDRICO = {
  origem: 'cuidado', registro_id: 'oc-9', residente_id: 'res-1', descricao: 'Oferecer água', previsto_em: '2099-01-01T10:00:00Z',
  prioridade: 'media', tipo_cuidado: 'controle_hidrico',
} as unknown as PlantaoItem

function comPermissoes(chaves: string[], ui: React.ReactElement) {
  permissoes.atuais = chaves
  return ui
}

beforeEach(() => {
  vi.clearAllMocks()
  mockGet.mockImplementation((url: string) => {
    if (url === '/balanco-hidrico/residentes/res-1') return Promise.resolve({ data: { medidas: [{ nome: 'Copo', volume_ml: 200 }] } } as any)
    throw new Error(`URL inesperada: ${url}`)
  })
})

describe('S6.5 (#468): atalho "Registrar líquidos" no cuidado de controle hídrico', () => {
  it('abre o diálogo do balanço; o líquido e o cuidado são dois registros separados', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: {} } as any)
    const onSalvo = vi.fn()
    render(comPermissoes(['execucoes:criar', 'balanco_hidrico:registrar'],
      <RegistrarCuidado item={HIDRICO} nomeResidente="Maria Sintética" onFechar={vi.fn()} onSalvo={onSalvo} />))
    const cuidado = within(await screen.findByRole('dialog', { name: 'Registrar cuidado' }))
    await user.click(cuidado.getByRole('button', { name: /Registrar líquidos/ }))
    const liquidos = within(await screen.findByRole('dialog', { name: 'Registrar líquidos' }))
    await user.click(await liquidos.findByRole('button', { name: /Copo · 200 mL/ }))
    await user.click(liquidos.getByRole('button', { name: 'Registrar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/balanco-hidrico/registros')
    expect(mockPost.mock.calls[0][1]).toMatchObject({ residente_id: 'res-1', tipo: 'entrada', medida: 'Copo' })
    // O cuidado não foi registrado por tabela: continua pedindo o resultado.
    expect(onSalvo).not.toHaveBeenCalled()
    expect(await screen.findByText(/Entrada registrada: Copo\. Marque o resultado do cuidado abaixo\./)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Realizado' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(2))
    expect(mockPost.mock.calls[1][0]).toBe('/execucoes-cuidado/')
    expect(mockPost.mock.calls[1][1]).not.toHaveProperty('volume_ml')
  })

  it('sem balanco_hidrico:registrar, ou em outro tipo de cuidado, não há atalho', async () => {
    const { unmount } = render(comPermissoes(['execucoes:criar'],
      <RegistrarCuidado item={HIDRICO} onFechar={vi.fn()} onSalvo={vi.fn()} />))
    await screen.findByRole('dialog', { name: 'Registrar cuidado' })
    expect(screen.queryByRole('button', { name: /Registrar líquidos/ })).toBeNull()
    unmount()
    render(comPermissoes(['execucoes:criar', 'balanco_hidrico:registrar'],
      <RegistrarCuidado item={{ ...HIDRICO, tipo_cuidado: 'banho' } as PlantaoItem} onFechar={vi.fn()} onSalvo={vi.fn()} />))
    await screen.findByRole('dialog', { name: 'Registrar cuidado' })
    expect(screen.queryByRole('button', { name: /Registrar líquidos/ })).toBeNull()
  })
})
