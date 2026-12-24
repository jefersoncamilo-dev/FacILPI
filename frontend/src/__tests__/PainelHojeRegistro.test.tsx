import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { PainelHoje } from '../components/prontuario/PainelHoje'
import { api } from '../services/api'
import { limitesDoDiaLocal } from '../lib/tempo'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

const BANHO = { origem: 'cuidado', registro_id: 'oc-1', residente_id: 'res-1', descricao: 'Banho assistido', previsto_em: '2099-01-01T10:00:00Z', prioridade: 'media' }
const DOSE = { origem: 'medicacao', registro_id: 'dp-1', residente_id: 'res-1', descricao: 'Dose prevista de medicação', previsto_em: '2099-01-01T10:00:00Z', prioridade: 'alta' }

function responde(itens: unknown[]) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/plantao/') return Promise.resolve({ data: itens } as any)
    throw new Error(`URL inesperada: ${url}`)
  })
}

const so = (chaves: string[]) => (chave?: string) => !chave || chaves.includes(chave)

beforeEach(() => { vi.clearAllMocks() })

describe('Pós-QA E5.7 — registrar cuidado pelo prontuário', () => {
  it('abre o mesmo diálogo do Meu Plantão e grava na mesma API', async () => {
    const user = userEvent.setup()
    responde([BANHO])
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<MemoryRouter><PainelHoje residenteId="res-1" nomeResidente="Maria Sintética" pode={so(['plantao:ler', 'execucoes:criar'])} /></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'Registrar Banho assistido' }))
    const dialogo = within(await screen.findByRole('dialog', { name: 'Registrar cuidado' }))
    // Revalidação 16/12 (E2.7): o diálogo mostra o nome, não o identificador interno.
    expect(dialogo.getByText(/Maria Sintética/)).toBeTruthy()
    expect(dialogo.queryByText(/res-1/)).toBeNull()
    responde([])
    await user.click(dialogo.getByRole('button', { name: 'Realizado' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/execucoes-cuidado/')
    expect(mockPost.mock.calls[0][1]).toMatchObject({ ocorrencia_id: 'oc-1', resultado: 'executada' })
    expect(await screen.findByText('Cuidado registrado.')).toBeTruthy()
    expect(await screen.findByText('Nada pendente para este residente agora.')).toBeTruthy()
  })

  it('sem execucoes:criar não oferece registrar; dose não tem botão de cuidado', async () => {
    responde([BANHO, DOSE])
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'administracoes:ler'])} /></MemoryRouter>)
    expect(await screen.findByText('Banho assistido')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Registrar/ })).toBeNull()
  })
})

describe('Revalidação 16/12 — aba Hoje igual ao Meu Plantão', () => {
  it('a fila começa 24 h atrás: dose atrasada conta e não aparece "Nada atrasado"', async () => {
    const ATRASADA = { ...DOSE, previsto_em: new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString(),
      medicacao: { medicamento: 'Paracetamol', dose: '1', unidade: 'cp', via: 'oral' } }
    responde([ATRASADA])
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'administracoes:ler'])} /></MemoryRouter>)
    expect(await screen.findByText('1 atrasado')).toBeTruthy()
    expect(screen.queryByText('Nada atrasado')).toBeNull()
    // Sem a lista de doses do dia, a dose fica na fila com o nome do remédio.
    expect(screen.getByText('Paracetamol 1 cp')).toBeTruthy()
    const params = (mockGet.mock.calls.find(c => c[0] === '/plantao/')![1] as any).params
    const desde = new Date(params.a_partir_de).getTime()
    expect(Date.now() - desde).toBeGreaterThan(23 * 60 * 60 * 1000)
  })

  it('com doses_previstas:ler, as doses do dia usam o cartão da Medicação (feita, recusada, com o nome)', async () => {
    const hoje = new Date().toISOString()
    mockGet.mockImplementation(((url: string) => {
      if (url === '/plantao/') return Promise.resolve({ data: [BANHO, { ...DOSE, previsto_em: hoje }] } as any)
      if (url === '/prescricoes/') return Promise.resolve({ data: [{ id: 'p1', residente_id: 'res-1', medicamento_id: 'm1', situacao: 'ativa',
        dose: '1', unidade: 'cp', via: 'oral', medicamento_snapshot: { nome: 'Losartana' } }] } as any)
      if (url === '/doses-previstas/') return Promise.resolve({ data: [
        { id: 'd1', residente_id: 'res-1', prescricao_id: 'p1', previsto_em: hoje, situacao: 'prevista', pendente: false },
        { id: 'd2', residente_id: 'res-1', prescricao_id: 'p1', previsto_em: hoje, situacao: 'prevista', pendente: false },
      ] } as any)
      if (url === '/administracoes/') return Promise.resolve({ data: [
        { id: 'a1', residente_id: 'res-1', dose_prevista_id: 'd1', resultado: 'administrada', ocorrido_em: hoje, executor_nome: 'Juliana Prado' },
        { id: 'a2', residente_id: 'res-1', dose_prevista_id: 'd2', resultado: 'recusada', ocorrido_em: hoje, executor_nome: 'Juliana Prado' },
      ] } as any)
      throw new Error(`URL inesperada: ${url}`)
    }) as any)
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'administracoes:ler', 'doses_previstas:ler'])} /></MemoryRouter>)
    const doses = await screen.findByRole('region', { name: 'Doses de hoje' })
    expect(await within(doses).findByText(/^Feita .* por Juliana Prado$/)).toBeTruthy()
    expect(within(doses).getByText(/^Recusada .* por Juliana Prado$/)).toBeTruthy()
    expect(within(doses).getAllByText('Losartana 1 cp')).toHaveLength(2)
    // A dose não se repete na fila de "O que está previsto".
    const fila = screen.getByRole('region', { name: 'O que está previsto' })
    expect(within(fila).queryByText(/Dose prevista de medicação/)).toBeNull()
    expect(within(fila).getByText('Banho assistido')).toBeTruthy()
  })

  it('R4 (#489): dose de ontem sem registro conta como atrasada e aparece na fila', async () => {
    const { inicio, fim } = limitesDoDiaLocal()
    const dose = (id: string, medicamento: string, quando: number) => ({ ...DOSE, registro_id: id,
      previsto_em: new Date(quando).toISOString(), medicacao: { medicamento, dose: '1', unidade: 'cp', via: 'oral' } })
    mockGet.mockImplementation(((url: string) => Promise.resolve({ data: url === '/plantao/' ? [
      dose('ontem', 'Paracetamol', inicio.getTime() - 60_000),
      dose('hoje', 'Losartana', Date.now()),
      dose('amanha', 'Metformina', fim.getTime() + 60_000),
    ] : [] })) as any)
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'administracoes:ler', 'doses_previstas:ler'])} /></MemoryRouter>)
    const fila = await screen.findByRole('region', { name: 'O que está previsto' })
    const ontem = (await within(fila).findByText('Paracetamol 1 cp')).closest('li')!
    expect(within(ontem).getByText('Atrasado')).toBeTruthy()
    expect(within(fila).getByText('Metformina 1 cp')).toBeTruthy()
    // A de hoje continua só no cartão "Doses de hoje".
    expect(within(fila).queryByText('Losartana 1 cp')).toBeNull()
  })
})

