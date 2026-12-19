import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { ResumoDeLeitura } from '../components/prontuario/AnamneseSocial'
import { Intercorrencias } from '../pages/Intercorrencias'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import { CATEGORIAS, contaComoQueda, formularioVazio, montarPayload, rotuloCategoria } from '../services/intercorrencias'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

vi.mock('../services/context', () => ({
  contextApi: {
    selectContext: vi.fn(),
    listInstitutions: vi.fn(async () => ({ data: [] })),
    listPerfis: vi.fn(async () => ({ data: [] })),
    permissoesDaSessao: vi.fn(),
  },
  resolveContextLabels: vi.fn(async (ctx: any) => ctx),
  logoutServidor: vi.fn(),
}))

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

const BASE = { residente_id: 'res-1', gravidade: 'leve', situacao: 'aberta', ocorrido_em: '2026-12-10T12:00:00Z' }
const LESAO = { ...BASE, id: 'i-lesao', tipo: 'Hiperemia no calcâneo', categoria: 'lesao_pressao' }
const LEGADO = { ...BASE, id: 'i-legado', tipo: 'Queda da cadeira (registro antigo)' }

function respondeIntercorrencias(registros: unknown[]) {
  mockGet.mockImplementation((async (url: string) => {
    if (url === '/intercorrencias/') return { data: registros }
    if (url === '/residentes/') return { data: [{ id: 'res-1', nome: 'Maria Sintética' }] }
    return { data: [] }
  }) as any)
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.setItem('facilpi_token', 'tok')
  localStorage.setItem('facilpi_context', JSON.stringify({ scope: 'ilpi', ilpiId: 'i1', perfilId: 'p1' }))
})

describe('#438 — categoria da intercorrência (regras)', () => {
  it('seis categorias com rótulo; sem categoria (legado) é "Outra"', () => {
    expect(CATEGORIAS.map(c => c.label)).toEqual(['Queda', 'Lesão por pressão', 'Infecção', 'Broncoaspiração', 'Evasão', 'Outra'])
    expect(rotuloCategoria('broncoaspiracao')).toBe('Broncoaspiração')
    expect(rotuloCategoria(null)).toBe('Outra')
    expect(rotuloCategoria(undefined)).toBe('Outra')
  })

  it('o registro novo começa sem categoria e não sai sem a escolha', () => {
    const form = { ...formularioVazio(), tipo: 'Escorregou' }
    expect(form.categoria).toBe('')
    expect(montarPayload('res-1', form)).toEqual({ erro: 'Escolha a categoria da intercorrência.', payload: null })
    expect(montarPayload('res-1', { ...form, categoria: 'evasao' }).payload).toMatchObject({ categoria: 'evasao', tipo: 'Escorregou' })
  })
})

describe('#438 — tela Intercorrências', () => {
  it('modal: escolha única grande; sem categoria não chama a API; com ela, envia', async () => {
    const user = userEvent.setup()
    respondeIntercorrencias([])
    mockPost.mockResolvedValueOnce({ data: { id: 'nova' } } as any)
    render(<MemoryRouter><Intercorrencias /></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: '+ Registrar intercorrência' }))
    const dialogo = within(screen.getByRole('dialog', { name: 'Registrar intercorrência' }))
    const grupo = within(dialogo.getByRole('radiogroup', { name: 'Categoria da intercorrência' }))
    expect(grupo.getAllByRole('radio')).toHaveLength(6)
    expect(grupo.getAllByRole('radio').some(r => (r as HTMLInputElement).checked)).toBe(false)

    await user.selectOptions(dialogo.getByLabelText('Residente'), 'res-1')
    await user.type(dialogo.getByLabelText('Descrição curta'), 'Saiu pelo portão')
    await user.click(dialogo.getByRole('button', { name: 'Registrar' }))
    expect(await dialogo.findByRole('alert')).toHaveTextContent('Escolha a categoria da intercorrência.')
    expect(mockPost).not.toHaveBeenCalled()

    await user.click(grupo.getByRole('radio', { name: 'Evasão' }))
    await user.click(dialogo.getByRole('button', { name: 'Registrar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][1]).toMatchObject({ residente_id: 'res-1', tipo: 'Saiu pelo portão', categoria: 'evasao' })
  })

  it('lista com o rótulo da categoria (legado como "Outra") e filtro no servidor', async () => {
    const user = userEvent.setup()
    respondeIntercorrencias([LESAO, LEGADO])
    render(<MemoryRouter><Intercorrencias /></MemoryRouter>)
    const lesao = (await screen.findByText('Hiperemia no calcâneo')).closest('article')!
    expect(within(lesao).getByText('Lesão por pressão')).toBeTruthy()
    const legado = screen.getByText('Queda da cadeira (registro antigo)').closest('article')!
    expect(within(legado).getByText('Outra')).toBeTruthy()

    await user.selectOptions(screen.getByLabelText('Categoria'), 'lesao_pressao')
    await waitFor(() => {
      const ultima = mockGet.mock.calls.filter(c => c[0] === '/intercorrencias/').at(-1)!
      expect((ultima[1] as any).params).toEqual({ categoria: 'lesao_pressao' })
    })
    await user.selectOptions(screen.getByLabelText('Categoria'), '')
    await waitFor(() => {
      const ultima = mockGet.mock.calls.filter(c => c[0] === '/intercorrencias/').at(-1)!
      expect((ultima[1] as any).params).toEqual({})
    })
  })
})

describe('#438 — anamnese: categoria "Queda" e quedas antigas pelo texto (decisão do PO)', () => {
  it('regra: "Queda" conta; "Outra"/legado conta pelo texto de antes; outra categoria explícita não', () => {
    // Queda nova categorizada, mesmo sem "queda" no texto.
    expect(contaComoQueda({ categoria: 'queda', tipo: 'Escorregou no banho' })).toBe(true)
    // Queda antiga só no texto: legado ficou "Outra" (ou veio sem categoria).
    expect(contaComoQueda({ categoria: 'outra', tipo: 'Queda da cadeira' })).toBe(true)
    expect(contaComoQueda({ categoria: null, tipo: 'QUEDA no corredor' })).toBe(true)
    // "Outra" que não é queda.
    expect(contaComoQueda({ categoria: 'outra', tipo: 'Febre à noite' })).toBe(false)
    // Recategorizada: categoria explícita vence o texto.
    expect(contaComoQueda({ categoria: 'lesao_pressao', tipo: 'Lesão após queda' })).toBe(false)
  })

  it('conta queda categorizada e queda antiga só no texto; não conta "Outra" sem queda, outra categoria nem estornada', async () => {
    mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes: ['intercorrencias:ler'] } } as any)
    mockGet.mockImplementation((async (url: string) => {
      if (url === '/intercorrencias/') {
        return { data: [
          { ...BASE, id: 'q1', tipo: 'Escorregou no banho', categoria: 'queda', ocorrido_em: '2026-12-01T12:00:00Z' },
          { ...BASE, id: 'antiga', tipo: 'Queda da cadeira (registro antigo)', categoria: 'outra', ocorrido_em: '2026-11-20T12:00:00Z' },
          { ...BASE, id: 'o1', tipo: 'Febre à noite', categoria: 'outra', ocorrido_em: '2026-12-08T12:00:00Z' },
          { ...BASE, id: 'lpp', tipo: 'Lesão após queda', categoria: 'lesao_pressao', ocorrido_em: '2026-12-09T12:00:00Z' },
          { ...BASE, id: 'q2', tipo: 'Caiu da cama', categoria: 'queda', ocorrido_em: '2026-12-05T12:00:00Z',
            estornado_em: '2026-12-05T13:00:00Z' },
        ] }
      }
      return { data: [] }
    }) as any)
    render(<AuthProvider><MemoryRouter><PermissoesProvider><ResumoDeLeitura residenteId="res-1" /></PermissoesProvider></MemoryRouter></AuthProvider>)
    expect(await screen.findByText('Quedas registradas')).toBeTruthy()
    expect(await screen.findByText(/^2 · última em 01\/12\/2026/)).toBeTruthy()
    const chamada = mockGet.mock.calls.find(c => c[0] === '/intercorrencias/')!
    // Sem filtro de categoria: as quedas antigas ficaram "Outra".
    expect((chamada[1] as any).params).toEqual({ residente_id: 'res-1', limit: 100 })
  })
})
