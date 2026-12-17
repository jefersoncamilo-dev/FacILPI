import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { RegistroViolencia } from '../components/prontuario/RegistroViolencia'
import { abasPermitidas } from '../pages/ResidenteProntuario'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import type { RegistroViolencia as Registro } from '../services/registroViolencia'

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

const REGISTRO: Registro = {
  id: 'rv-1', residente_id: 'res-1', tipo: 'financeira', tipo_outro: null, ocorrido_em: null, houve_denuncia: true,
  denuncia_detalhe: 'Delegacia do Idoso', observacao: 'Neto retinha o benefício', autor_nome: 'Ana Social',
  created_at: '2026-09-20T13:00:00Z', estornado_em: null, motivo_estorno: null,
}

function montar(permissoes: string[], registros: Registro[] = [REGISTRO]) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  mockGet.mockImplementation(async (url: string) =>
    (url.endsWith('/registro-violencia') ? { data: registros } : { data: [] }) as any)
  return render(
    <AuthProvider>
      <MemoryRouter>
        <PermissoesProvider><RegistroViolencia residenteId="res-1" /></PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.setItem('facilpi_token', 'tok')
  localStorage.setItem('facilpi_context', JSON.stringify({ scope: 'ilpi', ilpiId: 'i1', perfilId: 'p1' }))
})

const consultou = () => mockGet.mock.calls.some(([u]) => String(u).includes('registro-violencia'))

describe('E4.5 registro restrito de violência', () => {
  it('sem a permissão o cartão não aparece e nada é consultado', async () => {
    montar(['residentes:ler', 'anamnese_social:ler'])
    await waitFor(() => expect(mockPermissoes).toHaveBeenCalled())
    expect(screen.queryByRole('region', { name: /registro restrito/i })).not.toBeInTheDocument()
    expect(consultou()).toBe(false)
  })

  it('só abre a pedido (cada leitura é auditada) e mostra o registro', async () => {
    const user = userEvent.setup()
    montar(['registro_violencia:ler'])
    const cartao = await screen.findByRole('region', { name: /registro restrito/i })
    expect(consultou()).toBe(false)
    expect(within(cartao).queryByRole('button', { name: 'Novo registro' })).not.toBeInTheDocument()
    await user.click(within(cartao).getByRole('button', { name: 'Ver registros' }))
    expect(await within(cartao).findByText('Neto retinha o benefício')).toBeInTheDocument()
    expect(within(cartao).getByText('Houve denúncia ou registro: Delegacia do Idoso')).toBeInTheDocument()
    expect(within(cartao).queryByRole('button', { name: 'Estornar' })).not.toBeInTheDocument()
  })

  it('revalidação 16/12: com a chave de registrar, "Estornar" só aparece onde o backend permite (autor ou RT)', async () => {
    const user = userEvent.setup()
    const DE_OUTRA_PESSOA = { ...REGISTRO, id: 'rv-2', observacao: 'Registro de outra pessoa', pode_estornar: false }
    const PROPRIO = { ...REGISTRO, id: 'rv-3', observacao: 'Registro próprio', pode_estornar: true }
    montar(['registro_violencia:ler', 'registro_violencia:registrar'], [DE_OUTRA_PESSOA, PROPRIO])
    const cartao = await screen.findByRole('region', { name: /registro restrito/i })
    await user.click(within(cartao).getByRole('button', { name: 'Ver registros' }))
    const outro = (await within(cartao).findByText('Registro de outra pessoa')).closest('li') as HTMLElement
    const proprio = within(cartao).getByText('Registro próprio').closest('li') as HTMLElement
    expect(within(outro).queryByRole('button', { name: 'Estornar' })).not.toBeInTheDocument()
    expect(within(proprio).getByRole('button', { name: 'Estornar' })).toBeInTheDocument()
  })

  it('quem registra envia tipo, denúncia e observação, sem autoria', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: REGISTRO } as any)
    montar(['registro_violencia:ler', 'registro_violencia:registrar'])
    await user.click(await screen.findByRole('button', { name: 'Novo registro' }))
    const dialogo = await screen.findByRole('dialog')
    await user.click(within(dialogo).getByLabelText('Financeira'))
    await user.type(within(dialogo).getByLabelText('Observação'), 'Neto retinha o benefício')
    await user.click(within(dialogo).getByRole('button', { name: /salvar/i }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    const [url, corpo] = mockPost.mock.calls[0]
    expect(url).toBe('/residentes/res-1/registro-violencia')
    expect(corpo).toMatchObject({ tipo: 'financeira', houve_denuncia: false, observacao: 'Neto retinha o benefício' })
    expect(corpo).not.toHaveProperty('autor_nome')
  })

  it('a aba Social e família aparece para quem só tem o registro restrito', () => {
    expect(abasPermitidas(c => c === 'registro_violencia:ler').some(a => a.id === 'social')).toBe(true)
  })
})
