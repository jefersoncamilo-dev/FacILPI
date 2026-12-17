import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router'
import { Medicacao } from '../pages/Medicacao'
import { PermissoesProvider } from '../context/PermissoesContext'
import { api } from '../services/api'
import { horariosDoIntervalo, rotuloMinutos, rotuloPosologia } from '../services/medicacao'
import { horariosDaPrescricao } from '../components/prontuario/ResumoResidente'

// #436 (Fase B, M3): tipo de posologia na prescrição — horários fixos, "a cada X horas" e "se necessário".
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

const TODAS = [
  'medicamentos:ler', 'prescricoes:ler', 'prescricoes:criar', 'prescricoes:atualizar',
]

const BASE = {
  residente_id: 'res-1', medicamento_id: 'med-1', prescritor: 'Dra', prescritor_nome: 'Dra',
  dose: '1', unidade: 'cp', via: 'oral', frequencia: null, inicio: '2026-10-27', orientacoes: null,
  medicamento_snapshot: { nome: 'Paracetamol' },
}
const SOS = { tipo_posologia: 'se_necessario', sos_indicacao: 'Dor', sos_intervalo_minimo_min: 360, sos_max_doses_24h: 4,
              frequencia: 'se necessário' }
const PROG = (horarios: string[]) => ({ id: 'g', horarios, timezone: 'America/Sao_Paulo', vigencia_inicio: '2026-10-27T00:00:00Z', situacao: 'ativa' })

let prescricoes: any[] = []

function montar() {
  mockGet.mockImplementation((url: string) => {
    const r = (data: unknown) => Promise.resolve({ data } as any)
    if (url.includes('permissoes')) return r({ permissoes: TODAS })
    if (url === '/residentes/') return r([{ id: 'res-1', nome: 'Maria Silva' }])
    if (url === '/medicamentos/') return r([{ id: 'med-1', nome: 'Paracetamol', situacao: 'ativo' }])
    if (url === '/prescricoes/') return r(prescricoes)
    if (url === '/alergias/') return r([])
    throw new Error(`URL inesperada: ${url}`)
  })
  return render(
    <PermissoesProvider>
      <MemoryRouter initialEntries={['/residentes/res-1/medicacao']}>
        <Routes><Route path="/residentes/:id/medicacao" element={<Medicacao />} /></Routes>
      </MemoryRouter>
    </PermissoesProvider>,
  )
}

async function abrirNova(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: 'Nova prescrição' }))
  const form = screen.getByRole('form', { name: 'Nova prescrição' })
  await user.selectOptions(within(form).getByLabelText('Medicamento'), 'med-1')
  await user.type(within(form).getByLabelText('Dose'), '1')
  await user.type(within(form).getByLabelText('Unidade'), 'cp')
  return form
}

function criaRascunho(extra: Record<string, unknown>) {
  mockPost.mockImplementation((url: string) => {
    if (url === '/prescricoes/') {
      prescricoes = [{ ...BASE, id: 'p-1', situacao: 'rascunho', ...extra }]
      return Promise.resolve({ data: prescricoes[0] } as any)
    }
    throw new Error(url)
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  prescricoes = []
})

describe('Posologia (#436)', () => {
  it('horário fixo segue como antes: frequência livre e tipo horarios_fixos', async () => {
    const user = userEvent.setup()
    criaRascunho({})
    montar()
    const form = await abrirNova(user)
    expect(within(form).getByRole('radio', { name: 'Horários fixos' })).toBeChecked()
    await user.type(within(form).getByLabelText('Frequência'), '2 vezes ao dia')
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/', expect.objectContaining({
      tipo_posologia: 'horarios_fixos', frequencia: '2 vezes ao dia',
    })))
    const enviado = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(enviado).not.toHaveProperty('intervalo_horas')
    expect(enviado).not.toHaveProperty('sos_indicacao')
  })

  it('"a cada X horas": escolhe X da lista, sem frequência', async () => {
    const user = userEvent.setup()
    criaRascunho({ tipo_posologia: 'intervalo', intervalo_horas: 8, frequencia: 'a cada 8 h' })
    montar()
    const form = await abrirNova(user)
    await user.click(within(form).getByRole('radio', { name: 'A cada X horas' }))
    expect(within(form).queryByLabelText('Frequência')).toBeNull()
    const opcoes = within(within(form).getByLabelText('A cada')).getAllByRole('option').map(o => o.textContent)
    expect(opcoes).toEqual(['Selecione', '1 hora', '2 horas', '3 horas', '4 horas', '6 horas', '8 horas', '12 horas', '24 horas'])
    await user.selectOptions(within(form).getByLabelText('A cada'), '8')
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/', expect.objectContaining({
      tipo_posologia: 'intervalo', intervalo_horas: 8,
    })))
    expect(mockPost.mock.calls[0][1]).not.toHaveProperty('frequencia')
    const rascunhos = await screen.findByRole('region', { name: 'Rascunhos' })
    expect(within(rascunhos).getByText(/a cada 8 h · Prescritor/)).toBeInTheDocument()
  })

  it('"se necessário": indicação, intervalo mínimo e máximo são obrigatórios; o intervalo vai em minutos', async () => {
    const user = userEvent.setup()
    criaRascunho(SOS)
    montar()
    const form = await abrirNova(user)
    await user.click(within(form).getByRole('radio', { name: 'Se necessário' }))
    const indicacao = within(form).getByLabelText(/Indicação/)
    const intervalo = within(form).getByLabelText(/Intervalo mínimo/)
    const maximo = within(form).getByLabelText(/Máximo de doses/)
    for (const campo of [indicacao, intervalo, maximo]) expect(campo).toBeRequired()
    // Sem os campos, o navegador não envia.
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))
    expect(mockPost).not.toHaveBeenCalled()
    await user.type(indicacao, 'Dor')
    await user.type(intervalo, '6')
    await user.type(maximo, '4')
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/', expect.objectContaining({
      tipo_posologia: 'se_necessario', sos_indicacao: 'Dor', sos_intervalo_minimo_min: 360, sos_max_doses_24h: 4,
    })))
    const enviado = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(enviado).not.toHaveProperty('frequencia')
    expect(enviado).not.toHaveProperty('intervalo_horas')
    const rascunhos = await screen.findByRole('region', { name: 'Rascunhos' })
    expect(within(rascunhos).getByText(/Se necessário · Dor · Prescritor/)).toBeInTheDocument()
    expect(within(rascunhos).getByText('Intervalo mínimo: 6 h · Máximo: 4 doses em 24 horas')).toBeInTheDocument()
  })

  it('ativação do "a cada X horas" pede o primeiro horário e mostra a prévia antes de confirmar', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-2', situacao: 'rascunho', tipo_posologia: 'intervalo', intervalo_horas: 8, frequencia: 'a cada 8 h' }]
    mockPost.mockImplementation((url: string) => {
      if (url === '/prescricoes/p-2/ativar') {
        prescricoes = [{ ...prescricoes[0], situacao: 'ativa', programacao: PROG(['06:00', '14:00', '22:00']) }]
        return Promise.resolve({ data: prescricoes[0] } as any)
      }
      throw new Error(url)
    })
    montar()
    const rascunhos = await screen.findByRole('region', { name: 'Rascunhos' })
    await user.click(within(rascunhos).getByRole('button', { name: 'Ativar' }))
    expect(within(rascunhos).queryByLabelText(/Horários fixos/)).toBeNull()
    expect(within(rascunhos).getByText('Informe o primeiro horário para ver os horários do dia.')).toBeInTheDocument()
    await user.type(within(rascunhos).getByLabelText(/Primeiro horário \(a cada 8 h\)/), '06:00')
    expect(within(rascunhos).getByText('Horários do dia: 06:00, 14:00, 22:00')).toBeInTheDocument()
    await user.click(within(rascunhos).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-2/ativar', expect.objectContaining({
      primeiro_horario: '06:00', timezone: expect.any(String), vigencia_inicio: expect.any(String),
    })))
    expect(mockPost.mock.calls[0][1]).not.toHaveProperty('horarios')
    const ativas = await screen.findByRole('region', { name: 'Ativas' })
    expect(within(ativas).getByText(/a cada 8 h · Prescritor/)).toBeInTheDocument()
    expect(within(ativas).getByText('Horários: 06:00, 14:00, 22:00')).toBeInTheDocument()
  })

  it('ativação do SOS não pede horários', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-3', situacao: 'rascunho', ...SOS }]
    mockPost.mockImplementation((url: string) => {
      if (url === '/prescricoes/p-3/ativar') {
        prescricoes = [{ ...prescricoes[0], situacao: 'ativa', programacao: PROG([]) }]
        return Promise.resolve({ data: prescricoes[0] } as any)
      }
      throw new Error(url)
    })
    montar()
    const rascunhos = await screen.findByRole('region', { name: 'Rascunhos' })
    await user.click(within(rascunhos).getByRole('button', { name: 'Ativar' }))
    expect(within(rascunhos).queryByLabelText(/Horários fixos/)).toBeNull()
    expect(within(rascunhos).queryByLabelText(/Primeiro horário/)).toBeNull()
    expect(within(rascunhos).getByText('Sem horários: a dose é registrada quando for necessária (Dor).')).toBeInTheDocument()
    await user.click(within(rascunhos).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-3/ativar', expect.anything()))
    const enviado = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(enviado).not.toHaveProperty('horarios')
    expect(enviado).not.toHaveProperty('primeiro_horario')
    expect(await screen.findByRole('region', { name: 'Ativas' })).toBeInTheDocument()
  })

  it('substituir um SOS mantém a posologia e não manda frequência', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-4', situacao: 'ativa', ...SOS, programacao: PROG([]) }]
    mockPost.mockResolvedValue({ data: {} } as any)
    montar()
    const ativas = await screen.findByRole('region', { name: 'Ativas' })
    await user.click(within(ativas).getByRole('button', { name: 'Substituir' }))
    await user.clear(within(ativas).getByLabelText('Nova dose'))
    await user.type(within(ativas).getByLabelText('Nova dose'), '2')
    await user.type(within(ativas).getByLabelText('Motivo'), 'Ajuste')
    await user.click(within(ativas).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-4/substituir', expect.anything()))
    const corpo = mockPost.mock.calls[0][1] as { prescricao: Record<string, unknown>; programacao: Record<string, unknown> }
    expect(corpo.prescricao).toMatchObject({ dose: '2', tipo_posologia: 'se_necessario', sos_indicacao: 'Dor',
                                             sos_intervalo_minimo_min: 360, sos_max_doses_24h: 4 })
    expect(corpo.prescricao).not.toHaveProperty('frequencia')
    expect(corpo.programacao).not.toHaveProperty('horarios')
  })
})

describe('rótulos e prévia da posologia (#436)', () => {
  it('prévia do "a cada X horas" usa a mesma conta do servidor', () => {
    expect(horariosDoIntervalo('06:00', 8)).toEqual(['06:00', '14:00', '22:00'])
    expect(horariosDoIntervalo('09:30', 6)).toEqual(['03:30', '09:30', '15:30', '21:30'])
    expect(horariosDoIntervalo('20:00', 12)).toEqual(['08:00', '20:00'])
    expect(horariosDoIntervalo('07:00', 5)).toEqual([])
    expect(horariosDoIntervalo('', 8)).toEqual([])
  })

  it('rótulos para listas, prontuário e anamnese', () => {
    expect(rotuloPosologia({ tipo_posologia: 'se_necessario', sos_indicacao: 'Febre' })).toBe('Se necessário · Febre')
    expect(rotuloPosologia({ tipo_posologia: 'intervalo', intervalo_horas: 8, programacao: { horarios: ['06:00', '14:00', '22:00'] } }))
      .toBe('a cada 8 h: 06:00, 14:00, 22:00')
    expect(rotuloPosologia({ tipo_posologia: 'intervalo', intervalo_horas: 8 }, { comHorarios: false })).toBe('a cada 8 h')
    expect(rotuloPosologia({ tipo_posologia: 'horarios_fixos', programacao: { horarios: ['08:00'] } })).toBe('1 vez ao dia: 08:00')
    expect(rotuloPosologia({ frequencia: '2 vezes ao dia' })).toBe('2 vezes ao dia')
    expect(horariosDaPrescricao({ frequencia: 'se necessário', programacao: { horarios: [] },
                                  tipo_posologia: 'se_necessario', sos_indicacao: 'Dor' })).toBe('Se necessário · Dor')
    expect(rotuloMinutos(360)).toBe('6 h')
    expect(rotuloMinutos(90)).toBe('1 h 30 min')
    expect(rotuloMinutos(30)).toBe('30 min')
  })
})
