import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { MeuPlantao } from '../pages/MeuPlantao'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import { alternarDetalhe, detalhesDoRegistro, detalhesParaEnvio, rotuloTipoCuidado } from '../lib/cuidadoDetalhes'

// Sprint 6 (S6.2, #466): tipo de cuidado no PAIS e campos rápidos no registro e na correção.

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

const item = (id: string, descricao: string, tipo_cuidado?: string) => ({
  origem: 'cuidado', registro_id: id, residente_id: 'res-1', descricao,
  previsto_em: '2099-01-01T10:00:00Z', prioridade: 'media', tipo_cuidado,
})
const FRALDA = item('oc-1', 'Troca de fralda', 'troca_fralda')
const DECUBITO = item('oc-2', 'Mudar de posição', 'mudanca_decubito')
const SEM_TIPO = item('oc-3', 'Troca de fralda (antiga)')

function respondePlantao(itens: unknown[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/plantao/') return Promise.resolve({ data: itens } as any)
    if (url === '/residentes/') return Promise.resolve({ data: [{ id: 'res-1', nome: 'Maria Silva' }] } as any)
    return Promise.resolve({ data: [] } as any)
  })
  mockPost.mockResolvedValue({ data: {} } as any)
}

async function abrirRegistro(user: ReturnType<typeof userEvent.setup>) {
  await user.click((await screen.findAllByRole('button', { name: 'Registrar' }))[0])
  return within(await screen.findByRole('dialog', { name: 'Registrar cuidado' }))
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  vi.clearAllMocks()
})

describe('S6.2 — regras dos campos rápidos', () => {
  it('rótulo do tipo, desmarcar com segundo toque e limpeza do que deixou de valer', () => {
    expect(rotuloTipoCuidado('troca_fralda')).toBe('Troca de fralda')
    expect(rotuloTipoCuidado(null)).toBe('')
    let d = alternarDetalhe('troca_fralda', {}, 'diurese', true)
    d = alternarDetalhe('troca_fralda', d, 'aspecto_urina', 'clara')
    expect(d).toEqual({ diurese: true, aspecto_urina: 'clara' })
    // Sem diurese não há aspecto da urina: o campo some e o valor é limpo.
    expect(alternarDetalhe('troca_fralda', d, 'diurese', false)).toEqual({ diurese: false })
    expect(alternarDetalhe('troca_fralda', d, 'aspecto_urina', 'clara')).toEqual({ diurese: true })
  })

  it('envio leva só campos do tipo, nunca o tipo; vazio não vai', () => {
    expect(detalhesParaEnvio('banho', { modalidade: 'leito', posicao: 'dorsal', tipo: 'banho' })).toEqual({ modalidade: 'leito' })
    expect(detalhesParaEnvio('banho', {})).toBeUndefined()
    expect(detalhesParaEnvio(null, { modalidade: 'leito' })).toBeUndefined()
    expect(detalhesDoRegistro({ tipo: 'banho', modalidade: 'leito' })).toEqual({ modalidade: 'leito' })
  })
})

describe('S6.2 — Registrar cuidado', () => {
  it('troca de fralda: chips opcionais vão junto com "Realizado", sem o tipo', async () => {
    const user = userEvent.setup()
    respondePlantao([FRALDA])
    render(<MemoryRouter><MeuPlantao /></MemoryRouter>)
    const dialogo = await abrirRegistro(user)
    expect(dialogo.getByText(/Detalhes/)).toBeTruthy()
    const diurese = within(dialogo.getByRole('group', { name: 'Diurese' }))
    await user.click(diurese.getByRole('button', { name: 'Sim' }))
    expect(diurese.getByRole('button', { name: 'Sim' }).getAttribute('aria-pressed')).toBe('true')
    await user.click(within(dialogo.getByRole('group', { name: 'Aspecto da urina' })).getByRole('button', { name: 'Clara' }))
    await user.click(within(dialogo.getByRole('group', { name: 'Evacuação' })).getByRole('button', { name: 'Não' }))
    expect(dialogo.queryByRole('group', { name: 'Aspecto das fezes' })).toBeNull()
    await user.click(dialogo.getByRole('button', { name: 'Realizado' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const enviado = mockPost.mock.calls[0][1] as any
    expect(enviado.detalhes).toEqual({ diurese: true, aspecto_urina: 'clara', evacuacao: false })
    expect('tipo_cuidado' in enviado).toBe(false)
  })

  it('um toque em "Realizado" continua salvando, sem detalhes no envio', async () => {
    const user = userEvent.setup()
    respondePlantao([DECUBITO])
    render(<MemoryRouter><MeuPlantao /></MemoryRouter>)
    const dialogo = await abrirRegistro(user)
    expect(dialogo.getByRole('group', { name: 'Posição' })).toBeTruthy()
    await user.click(dialogo.getByRole('button', { name: 'Realizado' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect('detalhes' in (mockPost.mock.calls[0][1] as any)).toBe(false)
  })

  it('"Não realizado" não leva os detalhes marcados', async () => {
    const user = userEvent.setup()
    respondePlantao([DECUBITO])
    render(<MemoryRouter><MeuPlantao /></MemoryRouter>)
    const dialogo = await abrirRegistro(user)
    await user.click(within(dialogo.getByRole('group', { name: 'Posição' })).getByRole('button', { name: 'Lado direito' }))
    await user.click(dialogo.getByRole('button', { name: 'Não realizado' }))
    await user.click(dialogo.getByRole('button', { name: 'Residente dormindo' }))
    await user.click(dialogo.getByRole('button', { name: 'Salvar como não realizado' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect('detalhes' in (mockPost.mock.calls[0][1] as any)).toBe(false)
  })

  it('sem tipo marcado (nem pelo nome) não há campos rápidos', async () => {
    const user = userEvent.setup()
    respondePlantao([SEM_TIPO])
    render(<MemoryRouter><MeuPlantao /></MemoryRouter>)
    const dialogo = await abrirRegistro(user)
    expect(dialogo.queryByText(/Detalhes/)).toBeNull()
    expect(dialogo.queryByRole('group', { name: 'Diurese' })).toBeNull()
  })
})

describe('S6.2 — Corrigir registros', () => {
  const HA_10_MIN = new Date(Date.now() - 10 * 60_000).toISOString()
  const REGISTRO = {
    id: 'e7', residente_id: 'r1', ocorrencia_id: 'o7', resultado: 'executada', ocorrido_em: HA_10_MIN,
    descricao: 'Mudar de posição', executor_nome: 'Ana Cuidadora', estornado_em: null, substitui_id: null,
    tipo_cuidado: 'mudanca_decubito', detalhes: { tipo: 'mudanca_decubito', posicao: 'dorsal' },
  }

  it('o substituto começa com os detalhes gravados e leva a correção', async () => {
    const user = userEvent.setup()
    mockGet.mockImplementation((url: string) => {
      if (url === '/execucoes-cuidado/') return Promise.resolve({ data: [REGISTRO] } as any)
      if (url === '/residentes/') return Promise.resolve({ data: [{ id: 'r1', nome: 'Maria Souza' }] } as any)
      if (url === '/meu-plantao/') return Promise.resolve({ data: { gerado_em: new Date().toISOString(), areas: [] } } as any)
      return Promise.resolve({ data: [] } as any)
    })
    mockPost.mockResolvedValue({ data: {} } as any)
    mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes: ['plantao:ler', 'execucoes:ler', 'execucoes:criar', 'execucoes:corrigir'] } } as any)
    render(<AuthProvider><MemoryRouter><PermissoesProvider><MeuPlantao /></PermissoesProvider></MemoryRouter></AuthProvider>)
    await user.click(await screen.findByRole('button', { name: 'Mais ações' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Corrigir registros' }))
    const dialogo = within(screen.getByRole('dialog'))
    await user.click(await dialogo.findByRole('button', { name: /^Corrigir — Maria Souza, Mudar de posição/ }))
    await user.click(dialogo.getByRole('button', { name: 'Realizado' }))
    const posicao = within(dialogo.getByRole('group', { name: 'Posição' }))
    expect(posicao.getByRole('button', { name: /Dorsal/ }).getAttribute('aria-pressed')).toBe('true')
    await user.click(posicao.getByRole('button', { name: 'Lado esquerdo' }))
    await user.type(dialogo.getByLabelText(/Motivo da correção/), 'Posição anotada errada')
    await user.click(dialogo.getByRole('button', { name: 'Salvar correção' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/execucoes-cuidado/e7/estornar', {
      motivo: 'Posição anotada errada',
      substituto: { ocorrencia_id: 'o7', resultado: 'executada', ocorrido_em: HA_10_MIN, detalhes: { posicao: 'lateral_esquerdo' } },
    }))
  })
})
