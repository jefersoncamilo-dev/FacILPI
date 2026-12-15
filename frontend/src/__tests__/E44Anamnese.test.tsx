import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { AnamneseSocial } from '../components/prontuario/AnamneseSocial'
import { ResumoSocial, SocialFamilia } from '../components/prontuario/SocialFamilia'
import { abasPermitidas } from '../pages/ResidenteProntuario'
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
const mockPost = vi.mocked(api.post)
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

function versao(n: number, parcial: Partial<VersaoAnamnese> = {}): VersaoAnamnese {
  return {
    id: `an-${n}`, residente_id: 'res-1', versao: n, com_quem_residia: 'Com a filha', motivo_acolhimento: 'Cuidado contínuo',
    habitos: null, observacao_cognitiva: null, acompanhamento_medico: null, consideracoes: null,
    autor_nome: 'Ana Social', autor_registro: 'CRESS 12345/SP', created_at: '2026-09-20T13:00:00Z', ...parcial,
  }
}

function montar(permissoes: string[], versoes: VersaoAnamnese[], ui: React.ReactNode) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  mockGet.mockImplementation(async (url: string) => {
    if (url.endsWith('/anamnese-social')) return { data: versoes } as any
    if (url === '/familiares/') {
      return { data: [
        { id: 'fam-1', nome: 'João Filho', parentesco: 'Filho', telefone: '1199990000', tipo_responsabilidade: null },
        { id: 'fam-2', nome: 'Maria Filha', parentesco: 'Filha', telefone: '1188880000', tipo_responsabilidade: 'Responsável principal' },
      ] } as any
    }
    if (url.endsWith('/representacao-legal')) {
      return { data: { vigente: { id: 'rl-1', situacao: 'tem' }, historico: [], detalhes_visiveis: false } } as any
    }
    if (url === '/multidisciplinar/servico_social') {
      return { data: [{ id: 'at-1', residente_id: 'res-1', ocorrido_em: '2026-09-21T13:00:00Z', evolucao: 'Visita da filha',
        autor_nome: 'Ana Social', estornado_em: null, motivo_estorno: null }] } as any
    }
    return { data: [] } as any
  })
  return render(
    <AuthProvider>
      <MemoryRouter>
        <PermissoesProvider>{ui}</PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.setItem('facilpi_token', 'tok')
  localStorage.setItem('facilpi_context', JSON.stringify({ scope: 'ilpi', ilpiId: 'i1', perfilId: 'p1' }))
})

describe('E4.4 anamnese social', () => {
  it('a equipe técnica lê a vigente com autor e CRESS, e as anteriores ficam guardadas', async () => {
    const user = userEvent.setup()
    montar(['anamnese_social:ler'], [versao(2, { com_quem_residia: 'Sozinha' }), versao(1)], <AnamneseSocial residenteId="res-1" comResumo={false} />)
    const cartao = await screen.findByRole('region', { name: 'Anamnese social' })
    expect(await within(cartao).findByText('Sozinha')).toBeInTheDocument()
    expect(within(cartao).getByText(/Versão 2 · Ana Social · CRESS 12345\/SP/)).toBeInTheDocument()
    expect(within(cartao).queryByRole('button', { name: /nova versão/i })).not.toBeInTheDocument()
    await user.click(within(cartao).getByRole('button', { name: 'Versões anteriores (1)' }))
    expect(within(cartao).getByText('Com a filha')).toBeInTheDocument()
  })

  it('o Serviço Social salva nova versão a partir da vigente, sem enviar autoria', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: versao(2) } as any)
    montar(['anamnese_social:ler', 'anamnese_social:registrar'], [versao(1)], <AnamneseSocial residenteId="res-1" comResumo={false} />)
    await user.click(await screen.findByRole('button', { name: 'Nova versão' }))
    const dialogo = await screen.findByRole('dialog')
    expect(within(dialogo).getByLabelText('Com quem residia')).toHaveValue('Com a filha')
    await user.type(within(dialogo).getByLabelText('Hábitos e rotina'), 'Caminha cedo')
    await user.click(within(dialogo).getByRole('button', { name: 'Salvar nova versão' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    const [url, corpo] = mockPost.mock.calls[0]
    expect(url).toBe('/residentes/res-1/anamnese-social')
    expect(corpo).toEqual({
      com_quem_residia: 'Com a filha', motivo_acolhimento: 'Cuidado contínuo', habitos: 'Caminha cedo',
      observacao_cognitiva: null, acompanhamento_medico: null, consideracoes: null,
    })
    expect(await screen.findByText('Nova versão da anamnese salva.')).toBeInTheDocument()
  })

  it('a aba Social e família só mostra o que a sessão pode ler', async () => {
    const tem = (chaves: string[]) => abasPermitidas(c => !!c && chaves.includes(c)).some(a => a.id === 'social')
    expect(tem(['familiares:ler'])).toBe(true)
    expect(tem(['anamnese_social:ler'])).toBe(true)
    expect(tem(['residentes:ler'])).toBe(false)

    montar(['multidisciplinar.servico_social:ler'], [versao(1)], <SocialFamilia residenteId="res-1" />)
    const atendimentos = await screen.findByRole('region', { name: 'Atendimentos do Serviço Social' })
    expect(await within(atendimentos).findByText('Visita da filha')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/multidisciplinar/servico_social', { params: { residente_id: 'res-1' } })
    expect(mockGet.mock.calls.some(([u]) => String(u).includes('anamnese-social'))).toBe(false)
    expect(screen.queryByRole('region', { name: 'Anamnese social' })).not.toBeInTheDocument()
  })

  it('no Resumo fica só o contato principal e a situação, com link para a aba', async () => {
    montar(['familiares:ler', 'representacao_legal:ler'], [], <ResumoSocial residenteId="res-1" />)
    const cartao = await screen.findByRole('region', { name: 'Família e representação' })
    expect(await within(cartao).findByText('Maria Filha')).toBeInTheDocument()
    expect(within(cartao).getByRole('link', { name: '1188880000' })).toHaveAttribute('href', 'tel:1188880000')
    expect(within(cartao).queryByText('João Filho')).not.toBeInTheDocument()
    expect(await within(cartao).findByText('Tem representante legal (curador)')).toBeInTheDocument()
    expect(within(cartao).getByRole('link', { name: 'Ver Social e família' })).toHaveAttribute('href', '/residentes/res-1?aba=social')
  })
})
