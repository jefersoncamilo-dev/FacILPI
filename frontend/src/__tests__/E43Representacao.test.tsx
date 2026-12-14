import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { QuemResponde, RepresentacaoLegal } from '../components/prontuario/RepresentacaoLegal'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import type { LeituraRepresentacao, Representacao } from '../services/representacaoLegal'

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

function representacao(parcial: Partial<Representacao> = {}): Representacao {
  return {
    id: 'rl-1', residente_id: 'res-1', situacao: 'tem', registro: 'vigente',
    curador: { id: 'fam-1', nome: 'Maria Filha', parentesco: 'Filha' },
    responde: { acompanhamento: true, beneficios: false, bancario: true, saude: false },
    criado_em: '2026-09-20T10:00:00Z', criado_por_nome: 'Ana Social', encerrado_em: null, encerrado_por_nome: null,
    substitui_id: null, detalhes: null, ...parcial,
  }
}

function leitura(parcial: Partial<LeituraRepresentacao> = {}): LeituraRepresentacao {
  const vigente = representacao()
  return { vigente, historico: [vigente], detalhes_visiveis: false, ...parcial }
}

function montar(permissoes: string[], dados: LeituraRepresentacao, ui: React.ReactNode) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  mockGet.mockImplementation(async (url: string) => {
    if (url.endsWith('/representacao-legal')) return { data: dados } as any
    if (url === '/familiares/') {
      return { data: [
        { id: 'fam-1', nome: 'Maria Filha', parentesco: 'Filha', tipo_responsabilidade: 'responsavel_principal' },
        { id: 'fam-2', nome: 'João Filho', parentesco: 'Filho', tipo_responsabilidade: null },
      ] } as any
    }
    if (url === '/documentos/') return { data: [{ id: 'doc-1', tipo: 'Termo ou certidão de curatela', situacao: 'validado' }] } as any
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

describe('E4.3 representação legal', () => {
  it('a equipe vê quem responde e por quê, sem processo e sem botão de registrar', async () => {
    montar(['representacao_legal:ler'], leitura(), <RepresentacaoLegal residenteId="res-1" />)
    const cartao = await screen.findByRole('region', { name: 'Representação legal' })
    expect(await within(cartao).findByText('Maria Filha')).toBeInTheDocument()
    expect(within(cartao).getByText(/responde por: acompanhamento junto à instituição, assuntos bancários/i)).toBeInTheDocument()
    expect(within(cartao).queryByText('Número do processo')).not.toBeInTheDocument()
    expect(within(cartao).queryByRole('button', { name: /registrar/i })).not.toBeInTheDocument()
    // P20: sem texto jurídico nem selo de "interditado".
    expect(cartao.textContent).not.toMatch(/interdit/i)
  })

  it('Serviço Social registra a mudança escolhendo a mesma pessoa do responsável', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: representacao({ id: 'rl-2' }) } as any)
    montar(['representacao_legal:ler', 'representacao_legal:ler_detalhes', 'representacao_legal:registrar'],
      leitura({ vigente: null, historico: [], detalhes_visiveis: true }), <RepresentacaoLegal residenteId="res-1" />)
    await user.click(await screen.findByRole('button', { name: 'Registrar representação' }))
    const dialogo = await screen.findByRole('dialog')
    await user.click(await within(dialogo).findByRole('button', { name: /mesma pessoa do responsável \(maria filha\)/i }))
    expect(within(dialogo).getByLabelText('Curador(a)')).toHaveValue('fam-1')
    await user.click(within(dialogo).getByLabelText('Benefícios e rendimentos'))
    await user.type(within(dialogo).getByLabelText('Número do processo'), '0001234-55.2024.8.26.0114')
    await user.selectOptions(within(dialogo).getByLabelText('Documento anexo'), 'doc-1')
    await user.click(within(dialogo).getByRole('button', { name: 'Registrar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    const [url, corpo] = mockPost.mock.calls[0]
    expect(url).toBe('/residentes/res-1/representacao-legal')
    expect(corpo).toMatchObject({
      situacao: 'tem', curador_familiar_id: 'fam-1', responde_beneficios: true, responde_bancario: false,
      numero_processo: '0001234-55.2024.8.26.0114', documento_id: 'doc-1',
    })
    expect(await screen.findByText('Representação legal registrada.')).toBeInTheDocument()
  })

  it('a faixa mostra quem responde; sem a permissão nem consulta', async () => {
    const { unmount } = montar(['representacao_legal:ler'], leitura(), <QuemResponde residenteId="res-1" />)
    const linha = await screen.findByLabelText('Quem responde pelo residente')
    expect(linha).toHaveTextContent('Representante legal: Maria Filha (Filha) · responde por acompanhamento junto à instituição, assuntos bancários')
    unmount()
    mockGet.mockClear()
    montar(['residentes:ler'], leitura(), <QuemResponde residenteId="res-1" />)
    await waitFor(() => expect(mockPermissoes).toHaveBeenCalled())
    expect(screen.queryByLabelText('Quem responde pelo residente')).not.toBeInTheDocument()
    expect(mockGet.mock.calls.some(([u]) => String(u).includes('representacao-legal'))).toBe(false)
  })
})
