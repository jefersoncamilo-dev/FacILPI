import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { PermissoesProvider } from '../context/PermissoesContext'
import { Escala } from '../pages/Escala'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import type { CategoriaFuncionario, Dimensionamento, Regra } from '../services/dimensionamento'
import type { Turno } from '../services/escala'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() } }
})

vi.mock('../services/context', () => ({
  contextApi: { permissoesDaSessao: vi.fn() },
  resolveContextLabels: vi.fn(async (ctx: any) => ctx),
  logoutServidor: vi.fn(async () => ({ data: {} })),
}))

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const mockPut = vi.mocked(api.put)
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

// Valores SINTÉTICOS: não representam a RDC 502.
const DIURNO: Turno = { id: 't1', nome: 'Diurno', hora_inicio: '07:00', hora_fim: '19:00', situacao: 'ativo' }
const NOTURNO: Turno = { id: 't2', nome: 'Noturno', hora_inicio: '19:00', hora_fim: '07:00', situacao: 'ativo' }

const REGRA: Regra = {
  id: 'r1', versao: 1, situacao: 'ativa', criado_por: 'u1', criado_por_nome: 'RT Sintetica',
  created_at: '2031-03-01T12:00:00Z', substituida_em: null,
  referencia_normativa: 'Valores sinteticos', justificativa: 'Teste',
  requisitos: [{ nome: 'Cuidado direto', categorias: ['cuidador'], turno_ids: ['t1', 't2'],
    residentes_por_profissional: { 'Grau I': 4, 'Grau II': 2, 'Grau III': 1 }, minimo: 1 }],
}

const BASE: Dimensionamento = {
  data: '2031-03-10', fuso: 'America/Sao_Paulo', configurado: true, regra_versao: 1,
  referencia_normativa: 'Valores sinteticos', parcial: false,
  residentes: { ativos: 7, por_grau: { 'Grau I': 3, 'Grau II': 3, 'Grau III': 1 }, sem_grau: 0, graus_vencidos: 0 },
  itens: [
    { requisito: 'Cuidado direto', requisito_indice: 0, categorias: ['cuidador'], turno_id: 't1', turno_nome: 'Diurno',
      inicio: '2031-03-10T10:00:00Z', fim: '2031-03-10T22:00:00Z', necessario: 4, escalados: 4, sem_categoria: 0,
      faltam: 0, situacao: 'suficiente', presentes: null },
    { requisito: 'Cuidado direto', requisito_indice: 0, categorias: ['cuidador'], turno_id: 't2', turno_nome: 'Noturno',
      inicio: '2031-03-10T22:00:00Z', fim: '2031-03-11T10:00:00Z', necessario: 4, escalados: 1, sem_categoria: 2,
      faltam: 3, situacao: 'insuficiente', presentes: null },
  ],
  escalas_sem_turno: 0, turnos_inativos: 0, gerado_em: '2031-03-10T12:00:00Z',
}

const CATEGORIAS: CategoriaFuncionario[] = [
  { funcionario_id: 'f1', funcionario_nome: 'Ana Sintetica', situacao: 'ativo', categoria: 'cuidador', atualizado_por: 'u1', atualizado_em: null },
  { funcionario_id: 'f2', funcionario_nome: 'Bia Sintetica', situacao: 'ativo', categoria: null, atualizado_por: null, atualizado_em: null },
]

function comPermissoes(permissoes: string[]) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', ilpi_id: 'ilpi1', permissoes } } as any)
}

function responder(dia: Dimensionamento, regras: Regra[] = [REGRA]) {
  mockGet.mockImplementation((url: string) => {
    const rotas: Record<string, unknown> = {
      '/escala/dimensionamento': dia, '/dimensionamento/regras': regras, '/dimensionamento/categorias': CATEGORIAS,
      '/escala/turnos': [DIURNO, NOTURNO], '/escala/agora': { areas: [], plantoes_sem_area: [] },
    }
    return Promise.resolve({ data: url in rotas ? rotas[url] : [] } as any)
  })
}

async function abrirAba() {
  render(<MemoryRouter><PermissoesProvider><Escala /></PermissoesProvider></MemoryRouter>)
  await userEvent.click(await screen.findByRole('tab', { name: 'Dimensionamento' }))
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('Dimensionamento (#363)', () => {
  it('sem dimensionamento:ler a aba não aparece', async () => {
    comPermissoes(['escala:ler'])
    responder(BASE)
    render(<MemoryRouter><PermissoesProvider><Escala /></PermissoesProvider></MemoryRouter>)
    await screen.findByRole('tab', { name: 'Agora' })
    expect(screen.queryByRole('tab', { name: 'Dimensionamento' })).toBeNull()
    expect(mockGet).not.toHaveBeenCalledWith('/escala/dimensionamento', expect.anything())
  })

  it('mostra necessário × escalado por turno e destaca o turno insuficiente', async () => {
    comPermissoes(['escala:ler', 'dimensionamento:ler'])
    responder(BASE)
    await abrirAba()
    const noturno = await screen.findByRole('region', { name: 'Turno Noturno' })
    expect(within(noturno).getByText('Faltam 3')).toBeTruthy()
    expect(within(noturno).getByText(/2 escalados sem categoria não contaram/)).toBeTruthy()
    const diurno = screen.getByRole('region', { name: 'Turno Diurno' })
    expect(within(diurno).getByText('Suficiente')).toBeTruthy()
    expect(screen.queryByText(/Cálculo parcial/)).toBeNull()
    // Enfermagem só lê: sem botão de regra.
    expect(screen.queryByRole('button', { name: /regra/i })).toBeNull()
    expect(screen.getByText(/Versões da regra \(1\)/)).toBeTruthy()
  })

  it('indica cálculo parcial e os demais avisos', async () => {
    comPermissoes(['dimensionamento:ler'])
    responder({ ...BASE, parcial: true, escalas_sem_turno: 1, residentes: { ...BASE.residentes!, sem_grau: 2, graus_vencidos: 1 } })
    await abrirAba()
    expect(await screen.findByText(/Cálculo parcial/)).toBeTruthy()
    expect(screen.getByText(/2 residentes ativos sem grau confirmado ficaram fora da conta/)).toBeTruthy()
    expect(screen.getByText(/1 grau vencido entrou na conta/)).toBeTruthy()
    expect(screen.getByText(/1 escala sem turno não conta/)).toBeTruthy()
  })

  it('sem regra: estado "não configurado"; RT vê o botão de cadastrar', async () => {
    comPermissoes(['dimensionamento:ler', 'dimensionamento:gerenciar'])
    responder({ ...BASE, configurado: false, regra_versao: null, residentes: null, itens: [] }, [])
    await abrirAba()
    expect(await screen.findByText('Dimensionamento não configurado')).toBeTruthy()
    expect(screen.getByRole('button', { name: /Cadastrar regra/ })).toBeTruthy()
  })

  it('formulário valida antes de enviar e grava a regra sem tenant nem autor', async () => {
    comPermissoes(['dimensionamento:ler', 'dimensionamento:gerenciar'])
    responder({ ...BASE, configurado: false, regra_versao: null, residentes: null, itens: [] }, [])
    mockPost.mockResolvedValue({ data: REGRA } as any)
    await abrirAba()
    await userEvent.click(await screen.findByRole('button', { name: /Cadastrar regra/ }))
    const form = screen.getByRole('form', { name: 'Regra de dimensionamento' })
    expect(within(form).getByText(/Confira cada valor contra o texto vigente da RDC 502/)).toBeTruthy()

    await userEvent.click(within(form).getByRole('button', { name: 'Gravar regra' }))
    const erros = within(form).getByRole('alert')
    expect(within(erros).getByText('Requisito 1: informe o nome.')).toBeTruthy()
    expect(within(erros).getByText(/Informe a referência normativa/)).toBeTruthy()
    expect(mockPost).not.toHaveBeenCalled()

    await userEvent.type(within(form).getByLabelText('Nome'), 'Cuidado direto')
    await userEvent.click(within(form).getByLabelText('Cuidador(a)'))
    await userEvent.click(await within(form).findByLabelText(/Diurno/))
    for (const [grau, valor] of [['Grau I', '4'], ['Grau II', '2'], ['Grau III', '1']]) {
      await userEvent.type(within(form).getByLabelText(`Residentes por profissional — ${grau}`), valor)
    }
    await userEvent.type(within(form).getByLabelText('Referência normativa'), 'Valores sinteticos')
    await userEvent.type(within(form).getByLabelText('Justificativa'), 'Teste')
    await userEvent.click(within(form).getByRole('button', { name: 'Gravar regra' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const [url, corpo] = mockPost.mock.calls[0] as [string, any]
    expect(url).toBe('/dimensionamento/regras')
    expect(corpo).toEqual({
      referencia_normativa: 'Valores sinteticos', justificativa: 'Teste',
      requisitos: [{ nome: 'Cuidado direto', categorias: ['cuidador'], turno_ids: ['t1'],
        residentes_por_profissional: { 'Grau I': 4, 'Grau II': 2, 'Grau III': 1 }, minimo: 1 }],
    })
    expect(corpo).not.toHaveProperty('ilpi_id')
    expect(corpo).not.toHaveProperty('criado_por')
  })

  it('categoria: edita com funcionarios:atualizar; só lê sem ela', async () => {
    comPermissoes(['dimensionamento:ler', 'funcionarios:ler', 'funcionarios:atualizar'])
    responder(BASE)
    mockPut.mockResolvedValue({ data: { ...CATEGORIAS[1], categoria: 'enfermeiro' } } as any)
    await abrirAba()
    const select = await screen.findByLabelText('Categoria de Bia Sintetica')
    await userEvent.selectOptions(select, 'enfermeiro')
    await waitFor(() => expect(mockPut).toHaveBeenCalledWith('/dimensionamento/categorias/f2', { categoria: 'enfermeiro' }))
  })

  it('?aba=dimensionamento (destino do alerta) abre direto na aba', async () => {
    comPermissoes(['dimensionamento:ler'])
    responder(BASE)
    render(<MemoryRouter initialEntries={['/escala?aba=dimensionamento']}><PermissoesProvider><Escala /></PermissoesProvider></MemoryRouter>)
    expect(await screen.findByRole('region', { name: 'Turno Noturno' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'Dimensionamento' }).getAttribute('aria-selected')).toBe('true')
  })

  it('?aba=dimensionamento sem a chave cai em Agora', async () => {
    comPermissoes(['escala:ler'])
    responder(BASE)
    render(<MemoryRouter initialEntries={['/escala?aba=dimensionamento']}><PermissoesProvider><Escala /></PermissoesProvider></MemoryRouter>)
    await waitFor(() => expect(screen.getByRole('tab', { name: 'Agora' }).getAttribute('aria-selected')).toBe('true'))
    expect(mockGet).not.toHaveBeenCalledWith('/escala/dimensionamento', expect.anything())
  })

  it('categoria: sem funcionarios:atualizar não há seletor', async () => {
    comPermissoes(['dimensionamento:ler', 'funcionarios:ler'])
    responder(BASE)
    await abrirAba()
    await screen.findByText('Bia Sintetica')
    expect(screen.queryByLabelText('Categoria de Bia Sintetica')).toBeNull()
    expect(screen.getAllByText('Sem categoria').length).toBeGreaterThan(0)
  })
})
