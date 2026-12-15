import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { AnamneseSocial } from '../components/prontuario/AnamneseSocial'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import type { VersaoAnamnese } from '../services/anamneseSocial'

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
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

function versao(n: number, parcial: Partial<VersaoAnamnese> = {}): VersaoAnamnese {
  return {
    id: `an-${n}`, residente_id: 'res-1', versao: n, com_quem_residia: 'Com a filha', motivo_acolhimento: null,
    habitos: null, observacao_cognitiva: null, acompanhamento_medico: null, consideracoes: null,
    autor_nome: 'Ana Social', autor_registro: 'CRESS 12345/SP', created_at: '2026-09-20T13:00:00Z', ...parcial,
  }
}

let imprimir: ReturnType<typeof vi.fn>

beforeEach(() => {
  vi.clearAllMocks()
  imprimir = vi.fn()
  vi.stubGlobal('print', imprimir)
  localStorage.setItem('facilpi_token', 'tok')
  localStorage.setItem('facilpi_context', JSON.stringify({ scope: 'ilpi', ilpiId: 'i1', perfilId: 'p1' }))
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes: ['anamnese_social:ler'] } } as any)
  mockGet.mockImplementation(async (url: string) => {
    if (url.endsWith('/anamnese-social')) return { data: [versao(2, { com_quem_residia: 'Sozinha' }), versao(1, { autor_nome: 'Bia Social', autor_registro: null })] } as any
    if (url === '/residentes/res-1') return { data: { id: 'res-1', nome: 'Dona Maria', data_nascimento: '1940-05-01' } } as any
    return { data: [] } as any
  })
})

afterEach(() => vi.unstubAllGlobals())

function montar() {
  return render(
    <AuthProvider>
      <MemoryRouter>
        <PermissoesProvider><AnamneseSocial residenteId="res-1" comResumo={false} /></PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

describe('E4.6 ficha social impressa', () => {
  it('imprime a versão com residente e, no rodapé, autora, CRESS e data', async () => {
    const user = userEvent.setup()
    montar()
    await user.click(await screen.findByRole('button', { name: 'Imprimir a versão 2 da anamnese' }))
    const ficha = await screen.findByLabelText('Ficha social para impressão')
    await waitFor(() => expect(imprimir).toHaveBeenCalledTimes(1))
    expect(within(ficha).getByText('Dona Maria')).toBeInTheDocument()
    expect(within(ficha).getByText('Sozinha')).toBeInTheDocument()
    expect(ficha.querySelector('footer')).toHaveTextContent(/Registrado por Ana Social · CRESS 12345\/SP · 20\/09\/2026/)
    // Terminada a impressão, a ficha sai da página.
    window.dispatchEvent(new Event('afterprint'))
    await waitFor(() => expect(screen.queryByLabelText('Ficha social para impressão')).not.toBeInTheDocument())
  })

  it('versão anterior também imprime, e sem CRESS cadastrado o rodapé não inventa', async () => {
    const user = userEvent.setup()
    montar()
    await user.click(await screen.findByRole('button', { name: 'Versões anteriores (1)' }))
    await user.click(screen.getByRole('button', { name: 'Imprimir a versão 1 da anamnese' }))
    const ficha = await screen.findByLabelText('Ficha social para impressão')
    await waitFor(() => expect(imprimir).toHaveBeenCalled())
    const rodape = ficha.querySelector('footer')!
    expect(rodape).toHaveTextContent(/^Registrado por Bia Social · 20\/09\/2026/)
    expect(rodape.textContent).not.toMatch(/CRESS/)
  })
})
