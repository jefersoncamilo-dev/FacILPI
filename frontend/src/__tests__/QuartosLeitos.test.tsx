import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { QuartosLeitos } from '../pages/QuartosLeitos'
import { api } from '../services/api'
import { contextApi } from '../services/context'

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
const mockPut = vi.mocked(api.put)
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

const leito = (p: Record<string, unknown>) => ({ unidade: null, capacidade: 1, acessibilidade: null, residente_atual_id: null, situacao: 'livre', data_ocupacao: null, ...p })
const LEITOS = [
  leito({ id: 'l1', quarto: '101', leito: 'A', residente_atual_id: 'r1', data_ocupacao: '2026-09-01T10:00:00Z' }),
  leito({ id: 'l2', quarto: '101', leito: 'B' }),
  leito({ id: 'l3', quarto: '102', leito: 'A', situacao: 'manutencao' }),
  leito({ id: 'l4', quarto: '102', leito: 'B', situacao: 'inativo' }),
]
const RESIDENTES = [{ id: 'r1', nome: 'Antônia Ribeiro' }, { id: 'r2', nome: 'Benedito Carvalho' }]
const AUSENCIAS = [
  { id: 'a1', residente_id: 'r1', quarto_leito_id: 'l1', tipo: 'hospitalizacao', data_inicio: '2026-09-24T10:00:00Z', data_fim: null, motivo: 'Internação', observacoes: null },
]
const TUDO = ['quartos_leitos:ler', 'quartos_leitos:criar', 'quartos_leitos:atualizar', 'quartos_leitos:inativar', 'ausencias:ler', 'ausencias:criar', 'ausencias:atualizar', 'residentes:ler']

const CAPACIDADE_OK = { capacidade: 10, leitos_ativos: 3, acima: false }

function responde({ leitos = LEITOS as unknown, ausencias = AUSENCIAS as unknown, capacidade = CAPACIDADE_OK as unknown }: { leitos?: unknown; ausencias?: unknown; capacidade?: unknown } = {}) {
  mockGet.mockImplementation((url: string) => {
    const de = (x: unknown) => (x instanceof Error || (x as any)?.response ? Promise.reject(x) : Promise.resolve({ data: x } as any))
    if (url === '/quartos_leitos/') return de(leitos)
    if (url === '/quartos_leitos/capacidade') return de(capacidade)
    if (url === '/ausencias/') return de(ausencias)
    if (url === '/residentes/') return de(RESIDENTES)
    if (url === '/ocupacao_historico/') return de([])
    throw new Error(`URL inesperada: ${url}`)
  })
}

/** Leitos, residentes e ausências chegam por consultas independentes. */
const residentesCarregados = () => screen.findByText('Antônia Ribeiro')
const ausenciasCarregadas = () => screen.findByText(/Hospitalização desde/)

function renderTela(permissoes = TUDO) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  return render(<AuthProvider><MemoryRouter><PermissoesProvider><QuartosLeitos /></PermissoesProvider></MemoryRouter></AuthProvider>)
}

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
  responde()
})

describe('Quartos e leitos — visão', () => {
  it('resumo segue a regra dos leitos: ocupado = com residente; inativo fora dos ativos', async () => {
    renderTela()
    const resumo = within(await screen.findByRole('region', { name: 'Resumo da ocupação' }))
    await waitFor(() => expect(resumo.getByText('1/3')).toBeTruthy())
    expect(resumo.getByText('Livres').nextElementSibling?.textContent).toBe('1')
    expect(resumo.getByText('Indisponíveis').nextElementSibling?.textContent).toBe('1')
    // Ausências vêm de outra consulta (permissão própria): esperar por elas.
    expect((await resumo.findByText('Ausentes agora')).nextElementSibling?.textContent).toBe('1')
  })

  it('agrupa por quarto e mostra ocupante e ausência sem inventar regra', async () => {
    renderTela()
    const quarto101 = within(await screen.findByRole('region', { name: 'Quarto 101' }))
    const ocupado = quarto101.getByText('Leito A').closest('button')!
    expect(await within(ocupado).findByText('Antônia Ribeiro')).toBeTruthy()
    expect(await within(ocupado).findByText(/Hospitalização desde/)).toBeTruthy()
  })

  it('403 e falha de consulta não viram "nenhum leito"', async () => {
    responde({ leitos: { response: { status: 403, data: { detail: 'x' } } } })
    const sem = renderTela()
    expect(await screen.findByText('Seu perfil não acessa quartos e leitos. Fale com a coordenação.')).toBeTruthy()
    sem.unmount()
    responde({ leitos: new Error('rede') })
    renderTela()
    expect(await screen.findByText('Não foi possível carregar os leitos')).toBeTruthy()
    expect(screen.queryByText('Nenhum leito cadastrado')).toBeNull()
  })

  it('avisa quando os leitos ativos passam da capacidade licenciada, sem bloquear (#361)', async () => {
    responde({ capacidade: { capacidade: 2, leitos_ativos: 3, acima: true } })
    const acima = renderTela()
    const aviso = await screen.findByText('Leitos ativos acima da capacidade licenciada')
    expect(aviso.closest('[role="status"]')?.textContent).toContain('3 leitos ativos para uma capacidade licenciada de 2 residentes.')
    expect(screen.getByRole('button', { name: /Novo leito/ })).toBeTruthy()
    acima.unmount()

    responde()
    renderTela()
    await screen.findByRole('region', { name: 'Quarto 101' })
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/quartos_leitos/capacidade'))
    expect(screen.queryByText('Leitos ativos acima da capacidade licenciada')).toBeNull()
  })

  it('falha na consulta de capacidade não derruba a tela', async () => {
    responde({ capacidade: new Error('rede') })
    renderTela()
    expect(await screen.findByRole('region', { name: 'Quarto 101' })).toBeTruthy()
    expect(screen.queryByText('Leitos ativos acima da capacidade licenciada')).toBeNull()
  })
})

describe('Quartos e leitos — ações por estado', () => {
  it('leito livre: aloca só residente sem leito', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    renderTela()
    await residentesCarregados()
    await user.click((await screen.findByRole('region', { name: 'Quarto 101' })).querySelectorAll('button')[1] as HTMLElement)
    const dialog = within(await screen.findByRole('dialog'))
    const opcoes = within(dialog.getByLabelText('Alocar residente')).getAllByRole('option').map(o => o.textContent)
    expect(opcoes).toContain('Benedito Carvalho')
    expect(opcoes).not.toContain('Antônia Ribeiro')
    await user.selectOptions(dialog.getByLabelText('Alocar residente'), 'r2')
    await user.click(dialog.getByRole('button', { name: /Alocar/ }))
    expect(mockPost).toHaveBeenCalledWith('/quartos_leitos/l2/alocar', { residente_id: 'r2' })
    expect(await screen.findByText(/agora é de Benedito Carvalho\./)).toBeTruthy()
    expect(screen.queryByText(/alocado\(a\)/)).toBeNull()
  })

  it('leito ocupado: transfere para leito livre e não oferece mudança de situação nem inativação', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    renderTela()
    await ausenciasCarregadas()
    await user.click((await screen.findByRole('region', { name: 'Quarto 101' })).querySelectorAll('button')[0] as HTMLElement)
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.queryByLabelText('Situação do leito vazio')).toBeNull()
    expect(dialog.queryByRole('button', { name: 'Inativar leito' })).toBeNull()
    expect(dialog.getByText('O leito continua ocupado pelo residente durante a ausência.')).toBeTruthy()
    const destinos = within(dialog.getByLabelText('Transferir para')).getAllByRole('option').map(o => o.textContent)
    expect(destinos.some(t => t?.includes('Quarto 101 · Leito B'))).toBe(true)
    expect(destinos.some(t => t?.includes('Quarto 102'))).toBe(false)
    await user.selectOptions(dialog.getByLabelText('Transferir para'), 'l2')
    await user.click(dialog.getByRole('button', { name: /Transferir/ }))
    expect(mockPost).toHaveBeenCalledWith('/quartos_leitos/transferencia', { residente_id: 'r1', novo_leito_id: 'l2' })
  })

  it('leito vazio muda de situação pelo PUT; sem permissão de atualizar, nenhuma ação', async () => {
    const user = userEvent.setup()
    mockPut.mockResolvedValueOnce({ data: {} } as any)
    const gestao = renderTela()
    await user.click((await screen.findByRole('region', { name: 'Quarto 102' })).querySelectorAll('button')[0] as HTMLElement)
    await user.selectOptions(within(await screen.findByRole('dialog')).getByLabelText('Situação do leito vazio'), 'livre')
    expect(mockPut).toHaveBeenCalledWith('/quartos_leitos/l3', { situacao: 'livre' })
    gestao.unmount()

    renderTela(['quartos_leitos:ler', 'residentes:ler'])
    await user.click((await screen.findByRole('region', { name: 'Quarto 101' })).querySelectorAll('button')[1] as HTMLElement)
    const dialog = within(await screen.findByRole('dialog'))
    await waitFor(() => expect(dialog.queryByLabelText('Alocar residente')).toBeNull())
    expect(dialog.queryByRole('button', { name: 'Inativar leito' })).toBeNull()
  })

  it('leito vazio vai para higienização e aparece como indisponível (#361)', async () => {
    const user = userEvent.setup()
    mockPut.mockResolvedValueOnce({ data: {} } as any)
    responde({ leitos: [...LEITOS.slice(0, 3), leito({ id: 'l5', quarto: '103', leito: 'A', situacao: 'higienizacao' })] })
    renderTela()
    const quarto103 = within(await screen.findByRole('region', { name: 'Quarto 103' }))
    expect(quarto103.getByText('Em higienização')).toBeTruthy()
    const resumo = within(screen.getByRole('region', { name: 'Resumo da ocupação' }))
    expect(resumo.getByText('Indisponíveis').nextElementSibling?.textContent).toBe('2')

    await user.click((await screen.findByRole('region', { name: 'Quarto 101' })).querySelectorAll('button')[1] as HTMLElement)
    await user.selectOptions(within(await screen.findByRole('dialog')).getByLabelText('Situação do leito vazio'), 'higienizacao')
    expect(mockPut).toHaveBeenCalledWith('/quartos_leitos/l2', { situacao: 'higienizacao' })
  })

  it('409 do backend é mostrado com a mensagem dele', async () => {
    const user = userEvent.setup()
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'Residente já possui leito ocupado' } } })
    renderTela()
    await residentesCarregados()
    await user.click((await screen.findByRole('region', { name: 'Quarto 101' })).querySelectorAll('button')[1] as HTMLElement)
    const dialog = within(await screen.findByRole('dialog'))
    await user.selectOptions(dialog.getByLabelText('Alocar residente'), 'r2')
    await user.click(dialog.getByRole('button', { name: /Alocar/ }))
    expect(await screen.findByText('Residente já possui leito ocupado')).toBeTruthy()
  })
})

describe('Quartos e leitos — ausências', () => {
  it('registra retorno de ausência ativa', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    renderTela()
    await ausenciasCarregadas()
    await user.click(await screen.findByRole('tab', { name: 'Ausências' }))
    const ativas = within(await screen.findByRole('region', { name: 'Ausências ativas' }))
    await user.click(await ativas.findByRole('button', { name: /Registrar retorno/ }))
    expect(mockPost).toHaveBeenCalledWith('/ausencias/a1/encerrar', {})
  })

  it('nova ausência só lista residentes sem ausência ativa e vincula o leito atual', async () => {
    const user = userEvent.setup()
    responde({ ausencias: [] })
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    renderTela()
    await residentesCarregados()
    await user.click(await screen.findByRole('button', { name: /Registrar ausência/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Antônia Ribeiro' })
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r1')
    await user.type(dialog.getByLabelText('Motivo'), 'Consulta externa')
    await user.selectOptions(dialog.getByLabelText('Tipo'), 'saida_temporaria')
    await user.click(dialog.getByRole('button', { name: 'Registrar ausência' }))
    expect(mockPost).toHaveBeenCalledWith('/ausencias/', {
      residente_id: 'r1', tipo: 'saida_temporaria', motivo: 'Consulta externa', quarto_leito_id: 'l1',
    })
  })
})
