import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { Residentes } from '../pages/Residentes'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import { ResidenteCabecalho } from '../components/prontuario/ResidenteCabecalho'

// Dados sintéticos: nomes fictícios, nenhum dado real.
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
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

function renderCadastro(permissoes: string[]) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  mockGet.mockImplementation((() => Promise.resolve({ data: [] })) as any)
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={['/residentes?novo=1']}>
        <PermissoesProvider>
          <Routes><Route path="/residentes" element={<Residentes />} /></Routes>
        </PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

async function preencherBasico(user: ReturnType<typeof userEvent.setup>) {
  const dialogo = await screen.findByRole('dialog', { name: 'Novo residente' })
  await user.type(within(dialogo).getByLabelText('Nome completo'), 'Ana Sintética')
  await user.type(within(dialogo).getByLabelText('Nascimento'), '1940-05-10')
  return dialogo
}

const BASE = ['residentes:ler', 'residentes:criar']

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
})

describe('E4.1 — campos do cadastro', () => {
  it('grava RG, nome social, apelido, restrição alimentar e identificação civil, sem campo vazio', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: { id: 'n1', nome: 'Ana Sintética' } } as any)
    renderCadastro(BASE)
    const dialogo = await preencherBasico(user)
    await user.type(within(dialogo).getByLabelText('Nome social (opcional)'), 'Aninha')
    await user.type(within(dialogo).getByLabelText('RG (opcional)'), '12.345.678-9')
    await user.type(within(dialogo).getByLabelText('Restrição alimentar (opcional)'), 'Dieta hipossódica')
    await user.selectOptions(within(dialogo).getByLabelText('Estado civil'), 'viuvo')
    await user.type(within(dialogo).getByLabelText('Profissão'), 'Costureira')
    await user.click(within(dialogo).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    const [url, corpo] = mockPost.mock.calls[0]
    expect(url).toBe('/residentes/')
    expect(corpo).toEqual({
      nome: 'Ana Sintética', data_nascimento: '1940-05-10', sexo: 'M', nome_social: 'Aninha', rg: '12.345.678-9',
      restricao_alimentar: 'Dieta hipossódica', estado_civil: 'viuvo', profissao: 'Costureira',
    })
  })

  it('oferece foto e separa a restrição alimentar das alergias', async () => {
    renderCadastro(BASE)
    const dialogo = await screen.findByRole('dialog', { name: 'Novo residente' })
    expect(within(dialogo).getByRole('button', { name: 'Escolher foto' })).toBeInTheDocument()
    expect(within(dialogo).getByText(/Alergias são registradas à parte/)).toBeInTheDocument()
  })

  it('a ficha mostra a restrição alimentar a quem abre o cadastro', () => {
    render(<ResidenteCabecalho residente={{ id: 'r1', nome: 'Ana Sintética', apelido: 'Dona Ana', restricao_alimentar: 'Dieta hipossódica' }} />)
    expect(screen.getByText('Restrição alimentar:')).toBeInTheDocument()
    expect(screen.getByText(/Dieta hipossódica/)).toBeInTheDocument()
    expect(screen.getByText('Gosta de ser chamado(a): Dona Ana')).toBeInTheDocument()
  })
})
