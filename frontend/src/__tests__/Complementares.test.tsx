import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { Agenda, Estoque, Financeiro, Multidisciplinar, Pia } from '../pages/Complementares'
import { api } from '../services/api'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn() } }
})
const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const RES = { id: 'r1', nome: 'Dona Sintética' }

function responder(rotas: Record<string, unknown>) {
  mockGet.mockImplementation((url: string) => Promise.resolve({ data: url === '/residentes/' ? [RES] : rotas[url] ?? [] }) as any)
}

describe('Complementares', () => {
  beforeEach(() => { vi.clearAllMocks(); mockPost.mockResolvedValue({ data: {} } as any) })

  it('Agenda lista o evento com o residente', async () => {
    responder({ '/agenda/': [{ id: 'e', residente_id: 'r1', motivo: 'Consulta', especialidade: null, profissional: null, local: null, inicio_em: '2030-01-10T12:00:00Z', situacao: 'agendado', resultado: null, motivo_cancelamento: null }] })
    render(<MemoryRouter><Agenda /></MemoryRouter>)
    expect(await screen.findByText('Consulta')).toBeTruthy()
    await waitFor(() => expect(screen.getByText(/· Dona Sintética/)).toBeTruthy())
  })

  it('Agenda cancela pelo diálogo, com motivo obrigatório', async () => {
    responder({ '/agenda/': [{ id: 'e', residente_id: 'r1', motivo: 'Consulta', especialidade: null, profissional: null, local: null, inicio_em: '2030-01-10T12:00:00Z', situacao: 'agendado', resultado: null, motivo_cancelamento: null }] })
    render(<MemoryRouter><Agenda /></MemoryRouter>)
    await userEvent.click(await screen.findByRole('button', { name: 'Cancelar' }))
    await userEvent.type(await screen.findByLabelText('Por que foi cancelado?'), 'Família remarcou')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/agenda/e/cancelar', { texto: 'Família remarcou' }))
  })

  it('Multidisciplinar usa a área da rota; 403 mostra sem acesso', async () => {
    mockGet.mockRejectedValue({ response: { status: 403 } })
    render(<MemoryRouter initialEntries={['/multidisciplinar/nutricao']}><Routes><Route path="/multidisciplinar/:area" element={<Multidisciplinar />} /></Routes></MemoryRouter>)
    expect(await screen.findByText('Sem acesso')).toBeTruthy()
    expect(mockGet).toHaveBeenCalledWith('/multidisciplinar/nutricao')
  })

  it('PIA salva nova versão do residente escolhido', async () => {
    responder({})
    render(<MemoryRouter><Pia /></MemoryRouter>)
    await screen.findByRole('option', { name: 'Dona Sintética' })
    await userEvent.selectOptions(screen.getByLabelText('Residente'), 'r1')
    await userEvent.type(await screen.findByLabelText('Apoio social'), 'Filha')
    await userEvent.click(screen.getByRole('button', { name: 'Salvar nova versão' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    expect(mockPost.mock.calls[0][0]).toBe('/pia/r1')
    expect(mockPost.mock.calls[0][1]).toMatchObject({ apoio_social: 'Filha' })
  })

  it('E5.1: vindo da ficha, Agenda, Atendimentos e PIA abrem com o residente escolhido', async () => {
    responder({})
    const { unmount } = render(<MemoryRouter initialEntries={['/agenda?residente=r1']}><Agenda /></MemoryRouter>)
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/agenda/?residente_id=r1'))
    await screen.findByRole('option', { name: 'Dona Sintética' })
    expect((screen.getByLabelText('Residente') as HTMLSelectElement).value).toBe('r1')
    unmount()

    render(<MemoryRouter initialEntries={['/multidisciplinar/fisioterapia?residente=r1']}><Routes><Route path="/multidisciplinar/:area" element={<Multidisciplinar />} /></Routes></MemoryRouter>)
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/multidisciplinar/fisioterapia?residente_id=r1'))
  })

  it('E5.1: PIA aberto pela ficha já carrega as versões do residente', async () => {
    responder({})
    render(<MemoryRouter initialEntries={['/pia?residente=r1']}><Pia /></MemoryRouter>)
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/pia/r1'))
  })

  it('Estoque avisa abaixo do mínimo', async () => {
    responder({ '/estoque/itens': [{ id: 'i', nome: 'Luva', unidade: 'cx', categoria: null, localizacao: null, estoque_minimo: 5, saldo: 2, abaixo_do_minimo: true, lotes: [{ lote: 'L1', validade: null, saldo: 2 }] }] })
    render(<MemoryRouter><Estoque /></MemoryRouter>)
    expect(await screen.findByText('Abaixo do mínimo')).toBeTruthy()
  })

  it('Financeiro lança valor em centavos', async () => {
    responder({})
    render(<MemoryRouter><Financeiro /></MemoryRouter>)
    await screen.findByRole('option', { name: 'Dona Sintética' })
    await userEvent.selectOptions(screen.getByLabelText('Residente'), 'r1')
    await userEvent.type(screen.getByLabelText('Competência'), '2030-01')
    await userEvent.type(screen.getByLabelText('Valor (R$)'), '3500,50')
    await userEvent.type(screen.getByLabelText('Vencimento'), '2030-01-10')
    await userEvent.click(screen.getByRole('button', { name: 'Lançar mensalidade' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    expect(mockPost.mock.calls[0][1]).toMatchObject({ valor_centavos: 350050, competencia: '2030-01' })
  })

  it('E5.2: PIA mostra as versões anteriores, só leitura, com autor e data', async () => {
    const v = (versao: number, apoio: string, autor: string) => ({ id: `v${versao}`, versao, autor_nome: autor, created_at: '2026-12-01T12:00:00Z',
      informacoes_gerais: null, institucionalizacao: null, habitos_interesses: null, apoio_social: apoio, financas: null, historico_saude: null, planejamento_individual: null })
    responder({ '/pia/r1': [v(3, 'Filha e neto', 'AS Atual'), v(2, 'Filha', 'AS Antiga'), v(1, 'Ninguém', 'AS Primeira')] })
    render(<MemoryRouter><Pia /></MemoryRouter>)
    await screen.findByRole('option', { name: 'Dona Sintética' })
    await userEvent.selectOptions(screen.getByLabelText('Residente'), 'r1')
    expect(await screen.findByText('Versões anteriores (2)')).toBeTruthy()
    const lista = screen.getByRole('list', { name: 'Versões anteriores do PIA' })
    expect(lista.textContent).toContain('Versão 2 · AS Antiga')
    expect(lista.textContent).toContain('Versão 1 · AS Primeira')
    expect(lista.textContent).toContain('Apoio social: Ninguém')
    expect(lista.textContent).not.toContain('Filha e neto')
  })

  it('E5.3: agenda com tipo, participantes e observação; campo vazio não vai', async () => {
    responder({})
    render(<MemoryRouter initialEntries={['/agenda?residente=r1']}><Agenda /></MemoryRouter>)
    await screen.findByRole('option', { name: 'Dona Sintética' })
    await userEvent.selectOptions(screen.getByLabelText('Tipo'), 'reuniao_familiar')
    await userEvent.type(screen.getByLabelText('Motivo'), 'Adaptação')
    await userEvent.type(screen.getByLabelText('Data e hora'), '2030-01-10T14:00')
    await userEvent.type(screen.getByLabelText('Participantes'), 'Filha Ana')
    await userEvent.type(screen.getByLabelText('Observação'), 'Trazer documentos')
    await userEvent.click(screen.getByRole('button', { name: 'Agendar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    const [url, corpo] = mockPost.mock.calls[0] as [string, Record<string, unknown>]
    expect(url).toBe('/agenda/')
    expect(corpo).toMatchObject({ residente_id: 'r1', tipo: 'reuniao_familiar', motivo: 'Adaptação', participantes: 'Filha Ana', observacao: 'Trazer documentos' })
    expect(corpo).not.toHaveProperty('local')
    expect(corpo).not.toHaveProperty('autor_id')
  })

  it('E5.3: a lista mostra tipo e participantes', async () => {
    responder({ '/agenda/': [{ id: 'e', residente_id: 'r1', tipo: 'reuniao_familiar', motivo: 'Adaptação', participantes: 'Filha Ana', observacao: null,
      especialidade: null, profissional: null, local: null, inicio_em: '2030-01-10T12:00:00Z', situacao: 'agendado', resultado: null, motivo_cancelamento: null }] })
    render(<MemoryRouter><Agenda /></MemoryRouter>)
    expect(await screen.findByText('Reunião com a família: Adaptação')).toBeTruthy()
    expect(screen.getByText('Participantes: Filha Ana')).toBeTruthy()
  })
})
