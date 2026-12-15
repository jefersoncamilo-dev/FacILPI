import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { PermissoesProvider } from '../context/PermissoesContext'
import { RotaComPermissao } from '../components/RotaComPermissao'
import { api } from '../services/api'
import { contextApi } from '../services/context'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn() } }
})
vi.mock('../services/context', () => ({ contextApi: { permissoesDaSessao: vi.fn() } }))

const mockPost = vi.mocked(api.post)
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

function montar(permissoes: string[]) {
  mockPermissoes.mockResolvedValue({ data: { permissoes } } as any)
  const Tela = vi.fn(() => <p>Conteúdo da medicação</p>)
  render(<PermissoesProvider><RotaComPermissao tela="/medicacao" nome="a Medicação"><Tela /></RotaComPermissao></PermissoesProvider>)
  return Tela
}

describe('#389 E2.8: bloqueio na entrada da rota', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockPost.mockResolvedValue({ data: null } as any)
  })

  it('sem a permissão: negativa ao abrir, nada da tela é montado, negativa registrada uma vez', async () => {
    const Tela = montar(['residentes:ler'])
    expect(await screen.findByText('Sem acesso')).toBeInTheDocument()
    expect(screen.getByText('Seu perfil não acessa a Medicação. Fale com a coordenação.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Tentar/ })).toBeNull()
    expect(Tela).not.toHaveBeenCalled()
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost).toHaveBeenCalledWith('/auditoria/negativa', { tela: '/medicacao' })
  })

  it('com a permissão: abre a tela e não registra nada', async () => {
    montar(['prescricoes:ler'])
    expect(await screen.findByText('Conteúdo da medicação')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })
})
