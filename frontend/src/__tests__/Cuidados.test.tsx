import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, fireEvent, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { Cuidados } from '../pages/Cuidados'
import { PaisDetalhe } from '../pages/PaisDetalhe'
import { api } from '../services/api'
import { contextApi } from '../services/context'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() } }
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

const PLANO = {
  id: 'p1', residente_id: 'r1', versao: 1, objetivos: null, data_inicial: '2026-01-01', data_final: null, situacao: 'vigente',
  revisor_funcionario_id: null, aprovador_funcionario_id: null, revisado_em: null, aprovado_em: null,
  motivo_encerramento: null, encerrado_em: null, anterior_id: null, motivo_versao: null, superseded_by: null, created_at: null,
  necessidades: [{ id: 'n1', descricao: 'Risco de queda', situacao: 'ativa', origem: 'manual' }],
  metas: [{ id: 'm1', descricao: 'Zero quedas', situacao: 'ativa' }],
  intervencoes: [{ id: 'i1', descricao: 'Mudança de decúbito', situacao: 'ativa', perfil_responsavel: 'enfermagem' }],
}
const PROG = {
  id: 'g1', residente_id: 'r1', plano_id: 'p1', intervencao_id: 'i1', horarios: ['08:00', '14:00'], timezone: 'America/Sao_Paulo',
  vigencia_inicio: '2026-01-01T00:00:00Z', vigencia_fim: null, perfil_responsavel: 'enfermagem', prioridade: 'alta', situacao: 'ativa',
}
const OC = { id: 'o1', residente_id: 'r1', programacao_id: 'g1', intervencao_id: 'i1', previsto_em: '2026-10-24T17:00:00Z', situacao: 'prevista', pendente: true, motivo_cancelamento: null }

const RT = ['planos_cuidados:ler', 'programacoes:ler', 'programacoes:criar', 'ocorrencias:ler', 'ocorrencias:cancelar', 'residentes:ler']
const ENFERMAGEM = ['planos_cuidados:ler', 'programacoes:ler', 'programacoes:atualizar', 'ocorrencias:ler', 'ocorrencias:cancelar', 'residentes:ler']
const CUIDADOR = ['planos_cuidados:ler', 'programacoes:ler', 'ocorrencias:ler', 'residentes:ler']

function responde() {
  mockGet.mockImplementation((url: string) => {
    const de = (x: unknown) => Promise.resolve({ data: x } as any)
    if (url === '/planos-cuidados/p1') return de(PLANO)
    if (url === '/programacoes-cuidado/') return de([PROG])
    if (url === '/ocorrencias-cuidado/') return de([OC])
    if (url === '/residentes/') return de([{ id: 'r1', nome: 'Antônia Ribeiro' }])
    if (url === '/residentes/r1') return de({ id: 'r1', nome: 'Antônia Ribeiro' })
    if (url === '/funcionarios/') return de([])
    if (url === '/pais-propostas/') return de([])
    throw new Error(`URL inesperada: ${url}`)
  })
}

function renderEm(rota: string, permissoes: string[]) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[rota]}>
        <PermissoesProvider>
          <Routes>
            <Route path="/plano/:id" element={<PaisDetalhe />} />
            <Route path="/cuidados" element={<Cuidados />} />
          </Routes>
        </PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
  responde()
})

describe('M12 — programar horários no PAIS vigente', () => {
  it('RT programa horários de uma intervenção e o POST segue o contrato do backend', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: PROG } as any)
    renderEm('/plano/p1', RT)
    await user.click(await screen.findByRole('button', { name: 'Programar horários: Mudança de decúbito' }))
    // 08:00 e 14:00 já estão programados (PROG); E3.5 não deixa repetir.
    fireEvent.change(screen.getByLabelText('Horário 1'), { target: { value: '16:00' } })
    await user.click(screen.getByRole('button', { name: /Outro horário/ }))
    fireEvent.change(screen.getByLabelText('Horário 2'), { target: { value: '10:00' } })
    await user.selectOptions(screen.getByLabelText('Prioridade'), 'alta')
    await user.click(screen.getByRole('button', { name: 'Programar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/programacoes-cuidado/', expect.objectContaining({
      plano_id: 'p1', intervencao_id: 'i1', horarios: ['10:00', '16:00'], perfil_responsavel: 'enfermagem', prioridade: 'alta',
      timezone: expect.any(String), vigencia_inicio: expect.any(String),
    })))
    const corpo = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(corpo).not.toHaveProperty('ilpi_id')
    expect(corpo).not.toHaveProperty('autor_id')
    expect(await screen.findByText(/aparecem no Meu Plantão/)).toBeTruthy()
  })

  it('E3.5: vem com horário e prioridade da intervenção, marca o já programado e não deixa repetir', async () => {
    const user = userEvent.setup()
    responde()
    const padrao = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: any) => url === '/planos-cuidados/p1'
      ? Promise.resolve({ data: { ...PLANO, intervencoes: [{ ...PLANO.intervencoes[0], horario: '08:00 e 20h', prioridade: 'Alta', frequencia: '2 vezes ao dia' }] } } as any)
      : (padrao as any)(url, cfg)) as any)
    renderEm('/plano/p1', RT)
    expect(await screen.findByText('Programado: 08:00, 14:00')).toBeTruthy()
    expect(mockGet).toHaveBeenCalledWith('/programacoes-cuidado/', { params: { plano_id: 'p1', limit: 500 } })

    await user.click(screen.getByRole('button', { name: 'Programar horários: Mudança de decúbito' }))
    // 08:00 já existe: só 20:00 vem sugerido; a prioridade "Alta" do plano vem escolhida.
    expect((screen.getByLabelText('Horário 1') as HTMLInputElement).value).toBe('20:00')
    expect(screen.queryByLabelText('Horário 2')).toBeNull()
    expect((screen.getByLabelText('Prioridade') as HTMLSelectElement).value).toBe('alta')
    expect(screen.getByText(/No plano: 2 vezes ao dia\. Já programado: 08:00, 14:00\./)).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Horário 1'), { target: { value: '14:00' } })
    expect(screen.getByText('Já programado às 14:00. Escolha outro horário.')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Programar' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('sem programacoes:criar (Enfermagem, Cuidador) a ação não aparece', async () => {
    for (const perfil of [ENFERMAGEM, CUIDADOR]) {
      const { unmount } = renderEm('/plano/p1', perfil)
      expect(await screen.findByText('Mudança de decúbito')).toBeTruthy()
      expect(screen.queryByRole('button', { name: /Programar horários/ })).toBeNull()
      unmount()
    }
  })

  it('PAIS não vigente não oferece programação', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/planos-cuidados/p1') return Promise.resolve({ data: { ...PLANO, situacao: 'aprovado' } } as any)
      return Promise.resolve({ data: [] } as any)
    })
    renderEm('/plano/p1', RT)
    expect(await screen.findByText('Mudança de decúbito')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Programar horários/ })).toBeNull()
  })
})

describe('M12 — tela /cuidados', () => {
  it('lista por residente e área e Enfermagem cancela ocorrência com motivo', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: { ...OC, situacao: 'cancelada' } } as any)
    renderEm('/cuidados', ENFERMAGEM)
    expect(await screen.findByRole('region', { name: 'Antônia Ribeiro' })).toBeTruthy()
    expect(await screen.findByText('Mudança de decúbito')).toBeTruthy()
    expect(screen.getByText(/08:00, 14:00 · Enfermagem/)).toBeTruthy()
    expect(screen.getByRole('option', { name: 'Enfermagem' })).toBeTruthy()

    await user.click(screen.getByRole('button', { name: /Cancelar ocorrência de/ }))
    const confirmar = screen.getByRole('button', { name: 'Cancelar ocorrência' })
    expect((confirmar as HTMLButtonElement).disabled).toBe(true)
    await user.type(screen.getByLabelText('Motivo do cancelamento'), '  Residente em consulta externa ')
    await user.click(confirmar)
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/ocorrencias-cuidado/o1/cancelar', { motivo: 'Residente em consulta externa' }))
    expect(await screen.findByText(/Ocorrência cancelada/)).toBeTruthy()
  })

  it('Cuidador só lê: não vê cancelar', async () => {
    renderEm('/cuidados', CUIDADOR)
    expect(await screen.findByText('Mudança de decúbito')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Cancelar/ })).toBeNull()
  })
})

describe('E3.5: leitura do horário e da prioridade escritos no plano', () => {
  it('acha HH:MM e "8h", sem confundir "8 horas" com horário', async () => {
    const { horariosDoTexto, prioridadeDoTexto } = await import('../services/cuidados')
    expect(horariosDoTexto('08:00 e 20h')).toEqual(['08:00', '20:00'])
    expect(horariosDoTexto('às 7h30 e 19:30')).toEqual(['07:30', '19:30'])
    expect(horariosDoTexto('a cada 8 horas')).toEqual([])
    expect(horariosDoTexto(null)).toEqual([])
    expect(prioridadeDoTexto('Média')).toBe('media')
    expect(prioridadeDoTexto('urgente')).toBeNull()
  })
})

describe('E5.2 — programar todas as intervenções de uma vez', () => {
  const DUAS = {
    ...PLANO,
    intervencoes: [
      { id: 'i1', descricao: 'Mudança de decúbito', situacao: 'ativa', horario: '08:00 e 20h', prioridade: 'Alta', perfil_responsavel: 'enfermagem' },
      { id: 'i2', descricao: 'Hidratação', situacao: 'ativa', horario: null },
    ],
  }
  function semProgramacao(plano: Record<string, unknown>) {
    responde()
    const padrao = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: any) => url === '/planos-cuidados/p1' ? Promise.resolve({ data: plano } as any)
      : url === '/programacoes-cuidado/' ? Promise.resolve({ data: [] } as any) : (padrao as any)(url, cfg)) as any)
  }

  it('prévia com o horário da intervenção; a que não diz horário pede horário ou fica de fora; um POST só', async () => {
    const user = userEvent.setup()
    semProgramacao(DUAS)
    mockPost.mockResolvedValue({ data: [PROG] } as any)
    renderEm('/plano/p1', RT)
    await user.click(await screen.findByRole('button', { name: /Programar todas/ }))
    const previa = screen.getByRole('list', { name: 'Prévia da programação' })
    expect((within(previa).getByLabelText('Horários: Mudança de decúbito') as HTMLInputElement).value).toBe('08:00, 20:00')
    // Sem horário na intervenção: começa desmarcada.
    expect(within(previa).queryByLabelText('Horários: Hidratação')).toBeNull()
    await user.click(within(previa).getByRole('checkbox', { name: /Hidratação/ }))
    expect(screen.getByText(/não diz horário/)).toBeTruthy()
    expect((screen.getByRole('button', { name: /^Programar/ }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(within(previa).getByLabelText('Horários: Hidratação'), { target: { value: '10h, 16:00' } })
    await user.click(screen.getByRole('button', { name: 'Programar 2 intervenções' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const [url, corpo] = mockPost.mock.calls[0] as [string, { itens: Record<string, unknown>[] }]
    expect(url).toBe('/programacoes-cuidado/lote')
    expect(corpo.itens).toEqual([
      expect.objectContaining({ plano_id: 'p1', intervencao_id: 'i1', horarios: ['08:00', '20:00'], prioridade: 'alta', perfil_responsavel: 'enfermagem' }),
      expect.objectContaining({ plano_id: 'p1', intervencao_id: 'i2', horarios: ['10:00', '16:00'], prioridade: 'media' }),
    ])
    for (const item of corpo.itens) expect(item).not.toHaveProperty('ilpi_id')
    expect(await screen.findByText(/2 intervenções programadas/)).toBeTruthy()
  })

  it('ao pôr em vigência, a prévia abre sozinha; sem programacoes:criar, não abre', async () => {
    const user = userEvent.setup()
    let situacao = 'aprovado'
    responde()
    const padrao = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: any) => url === '/planos-cuidados/p1' ? Promise.resolve({ data: { ...DUAS, situacao } } as any)
      : url === '/programacoes-cuidado/' ? Promise.resolve({ data: [] } as any) : (padrao as any)(url, cfg)) as any)
    mockPost.mockImplementation((async () => { situacao = 'vigente'; return { data: {} } }) as any)
    renderEm('/plano/p1', [...RT, 'planos_cuidados:aprovar'])
    await user.click(await screen.findByRole('button', { name: 'Colocar em vigência' }))
    expect(await screen.findByRole('list', { name: 'Prévia da programação' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Agora não' }))
    await waitFor(() => expect(screen.queryByRole('list', { name: 'Prévia da programação' })).toBeNull())
  })

  it('sem programacoes:criar não há "Programar todas"', async () => {
    semProgramacao(DUAS)
    renderEm('/plano/p1', ENFERMAGEM)
    expect(await screen.findByText('Hidratação')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Programar todas/ })).toBeNull()
  })
})
