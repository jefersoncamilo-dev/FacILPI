import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { AdmissaoDetalhe } from '../pages/AdmissaoDetalhe'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import type { Admissao, VerificacaoPendencias } from '../services/admissoes'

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

const TUDO = ['admissoes:ler', 'admissoes:criar', 'admissoes:avancar', 'admissoes:concluir', 'admissoes:cancelar',
  'admissoes:reabrir', 'admissoes:atualizar', 'residentes:ler', 'residentes:criar', 'sinais_vitais:criar']

function admissao(parcial: Partial<Admissao> = {}): Admissao {
  return {
    id: 'adm-1', ilpi_id: 'i1', residente_id: 'res-1', situacao: 'documentacao', autor_id: 'u1',
    responsavel_funcionario_id: null, iniciada_em: '2026-09-20T10:00:00Z', concluida_em: null,
    cancelada_em: null, desistencia_em: null, motivo_cancelamento: null, motivo_desistencia: null,
    contrato_registrado_em: null, contrato_documento_id: null, avaliacoes_requeridas: [], lock_version: 3,
    created_at: '2026-09-20T10:00:00Z', updated_at: '2026-09-20T10:00:00Z', ...parcial,
  }
}

function verificacao(parcial: Partial<VerificacaoPendencias> = {}): VerificacaoPendencias {
  return {
    admissao_id: 'adm-1', lock_version: 3, data_verificacao: '2026-09-25', documentos: [],
    avaliacoes_requeridas: [], quarto_leito_ids: [], pais_ids: [], pendencias: [], requisitos_cumpridos: true, ...parcial,
  }
}

function renderDetalhe(permissoes = TUDO) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={['/admissoes/adm-1']}>
        <PermissoesProvider>
          <Routes>
            <Route path="/admissoes/:id" element={<AdmissaoDetalhe />} />
          </Routes>
        </PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

/** GET por URL; `estado` permite trocar a resposta entre recarregamentos. */
function respondeDetalhe(estado: { admissao: Admissao; verificacao: VerificacaoPendencias }) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/admissoes/adm-1') return Promise.resolve({ data: estado.admissao } as any)
    if (url === '/admissoes/adm-1/pendencias') return Promise.resolve({ data: estado.verificacao } as any)
    if (url === '/admissoes/adm-1/historico') return Promise.resolve({ data: [] } as any)
    if (url === '/residentes/res-1') return Promise.resolve({ data: { id: 'res-1', nome: 'Antônia Ribeiro' } } as any)
    throw new Error(`URL inesperada: ${url}`)
  })
}

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
})

function respondeComLeitos(estado: { admissao: Admissao; verificacao: VerificacaoPendencias }, leitos: unknown[]) {
  respondeDetalhe(estado)
  const padrao = mockGet.getMockImplementation()!
  mockGet.mockImplementation(((url: string, cfg?: unknown) => url === '/quartos_leitos/'
    ? Promise.resolve({ data: leitos } as any) : padrao(url, cfg as any)) as any)
}

const CONFIG = { documentos_obrigatorios: ['RG', 'CPF'], escalas_obrigatorias: ['katz'], grau_obrigatorio: true, definida: true }

describe('E4.2 — etapas da admissão com requisitos reais', () => {
  it('Documentação nomeia o documento exigido que nem foi cadastrado e bloqueia', async () => {
    respondeDetalhe({
      admissao: admissao(),
      verificacao: verificacao({
        configuracao: CONFIG,
        documentos: [{ id: 'd1', tipo: 'RG', obrigatorio: true, situacao: 'validado', validade: null, cumprido: true }],
        pendencias: [{ codigo: 'documentacao_pendente', origem: 'parametros_ilpi.documentos_obrigatorios_admissao', motivo: 'documento_ausente', tipo: 'CPF' }],
        requisitos_cumpridos: false,
      }),
    })
    renderDetalhe()
    const exigidos = await screen.findByRole('region', { name: 'Documentos exigidos' })
    expect(within(exigidos).getByText('RG').parentElement!.textContent).toContain('Validado')
    expect(within(exigidos).getByText('CPF').parentElement!.textContent).toContain('Não cadastrado')
    expect(within(screen.getByRole('region', { name: 'Etapa atual' })).getByText('Documento obrigatório não cadastrado: CPF')).toBeTruthy()
    expect(screen.getByRole('button', { name: /Avançar para Avaliações/ })).toBeDisabled()
  })

  it('sem configuração, diz que a ILPI ainda não definiu (não "nenhuma pendência" sozinho)', async () => {
    respondeDetalhe({ admissao: admissao(), verificacao: verificacao({ configuracao: { documentos_obrigatorios: [], escalas_obrigatorias: [], grau_obrigatorio: false, definida: false } }) })
    renderDetalhe()
    expect(await screen.findByText(/ainda não definiu os documentos exigidos na admissão/)).toBeTruthy()
  })

  it('Avaliações lista as escalas com botão para aplicar e o grau no mesmo lugar', async () => {
    respondeDetalhe({
      admissao: admissao({ situacao: 'avaliacoes' }),
      verificacao: verificacao({
        configuracao: CONFIG,
        avaliacoes_requeridas: [{ tipo: 'Funcional', instrumento: 'Katz', origem: 'parametros_ilpi.escalas_obrigatorias_admissao', cumprido: false }],
        grau: null,
        pendencias: [
          { codigo: 'avaliacao_requerida_pendente', origem: 'parametros_ilpi.escalas_obrigatorias_admissao', tipo: 'Funcional', instrumento: 'Katz' },
          { codigo: 'grau_pendente', origem: 'graus_dependencia.situacao=ativo' },
        ],
        requisitos_cumpridos: false,
      }),
    })
    renderDetalhe([...TUDO, 'avaliacoes:criar', 'grau_dependencia:criar'])
    const exigidas = await screen.findByRole('region', { name: 'Avaliações exigidas' })
    expect(within(exigidas).getByRole('link', { name: 'Aplicar Katz' }).getAttribute('href'))
      .toBe('/avaliacoes?residente=res-1&novo=1&tipo=Funcional&instrumento=Katz')
    expect(within(exigidas).getByRole('link', { name: 'Confirmar grau' })).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Etapa atual' })).getByText('Grau de dependência ainda não confirmado')).toBeTruthy()
    expect(screen.getByRole('button', { name: /Avançar para Contrato/ })).toBeDisabled()
  })

  it('Quarto e leito mostra o leito alocado em outra tela', async () => {
    respondeDetalhe({
      admissao: admissao({ situacao: 'quarto_leito' }),
      verificacao: verificacao({ leitos: [{ id: 'l1', quarto: '12', leito: 'A', unidade: null }], quarto_leito_ids: ['l1'] }),
    })
    renderDetalhe()
    const leito = await screen.findByRole('region', { name: 'Leito do residente' })
    expect(within(leito).getByText('Quarto 12 · Leito A')).toBeTruthy()
  })

  it('sem leito, deixa escolher um leito livre e aloca pela API de leitos', async () => {
    const user = userEvent.setup()
    respondeComLeitos({
      admissao: admissao({ situacao: 'quarto_leito' }),
      verificacao: verificacao({ leitos: [], pendencias: [{ codigo: 'quarto_leito_pendente', origem: 'quartos_leitos.residente_atual_id' }], requisitos_cumpridos: false }),
    }, [
      { id: 'l1', unidade: null, quarto: '12', leito: 'A', capacidade: 1, acessibilidade: null, residente_atual_id: null, situacao: 'livre', data_ocupacao: null },
      { id: 'l2', unidade: null, quarto: '12', leito: 'B', capacidade: 1, acessibilidade: null, residente_atual_id: 'outro', situacao: 'livre', data_ocupacao: null },
    ])
    mockPost.mockResolvedValue({ data: {} } as any)
    renderDetalhe([...TUDO, 'quartos_leitos:ler', 'quartos_leitos:atualizar'])
    const select = await screen.findByLabelText('Escolher leito livre')
    expect(within(select).queryByText('Quarto 12 · Leito B')).toBeNull()
    await user.selectOptions(select, 'l1')
    await user.click(screen.getByRole('button', { name: /Alocar leito/ }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/quartos_leitos/l1/alocar', { residente_id: 'res-1' }))
  })
})
