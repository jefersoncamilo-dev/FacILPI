import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { PainelHoje } from '../components/prontuario/PainelHoje'
import { api } from '../services/api'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

const BANHO = { origem: 'cuidado', registro_id: 'oc-1', residente_id: 'res-1', descricao: 'Banho assistido', previsto_em: '2099-01-01T10:00:00Z', prioridade: 'media' }
const DOSE = { origem: 'medicacao', registro_id: 'dp-1', residente_id: 'res-1', descricao: 'Dose prevista de medicação', previsto_em: '2099-01-01T10:00:00Z', prioridade: 'alta' }

function responde(itens: unknown[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/plantao/') return Promise.resolve({ data: itens } as any)
    throw new Error(`URL inesperada: ${url}`)
  })
}

const so = (chaves: string[]) => (chave?: string) => !chave || chaves.includes(chave)

beforeEach(() => { vi.clearAllMocks() })

describe('Pós-QA E5.7 — registrar cuidado pelo prontuário', () => {
  it('abre o mesmo diálogo do Meu Plantão e grava na mesma API', async () => {
    const user = userEvent.setup()
    responde([BANHO])
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'execucoes:criar'])} /></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'Registrar Banho assistido' }))
    const dialogo = within(await screen.findByRole('dialog', { name: 'Registrar cuidado' }))
    responde([])
    await user.click(dialogo.getByRole('button', { name: 'Realizado' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/execucoes-cuidado/')
    expect(mockPost.mock.calls[0][1]).toMatchObject({ ocorrencia_id: 'oc-1', resultado: 'executada' })
    expect(await screen.findByText('Cuidado registrado.')).toBeTruthy()
    expect(await screen.findByText('Nada pendente para este residente agora.')).toBeTruthy()
  })

  it('sem execucoes:criar não oferece registrar; dose não tem botão de cuidado', async () => {
    responde([BANHO, DOSE])
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'administracoes:ler'])} /></MemoryRouter>)
    expect(await screen.findByText('Banho assistido')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Registrar/ })).toBeNull()
  })
})
