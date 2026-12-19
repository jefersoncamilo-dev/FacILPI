import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { Agenda } from '../pages/Complementares'
import { ToastProvider } from '../components/ui/toast'
import { api } from '../services/api'

/** E3.1 (#471): Agenda confirma agendar/concluir/cancelar e barra o clique duplo. */

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn() } }
})
const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const RES = { id: 'r1', nome: 'Dona Sintética' }
const EVENTO = { id: 'e', residente_id: 'r1', motivo: 'Consulta', especialidade: null, profissional: null, local: null, inicio_em: '2030-01-10T12:00:00Z', situacao: 'agendado', resultado: null, motivo_cancelamento: null }

function responder(agenda: unknown[] = []) {
  mockGet.mockImplementation((url: string) => Promise.resolve({ data: url === '/residentes/' ? [RES] : url.startsWith('/agenda/') ? agenda : [] }) as any)
}

/** Promessa que o teste resolve quando quiser: deixa a requisição "em curso". */
function adiada<T>() {
  let resolver!: (v: T) => void
  let rejeitar!: (e: unknown) => void
  const promessa = new Promise<T>((res, rej) => { resolver = res; rejeitar = rej })
  return { promessa, resolver, rejeitar }
}

function abrir(url = '/agenda?residente=r1') {
  render(<ToastProvider><MemoryRouter initialEntries={[url]}><Agenda /></MemoryRouter></ToastProvider>)
}

async function preencherAgendamento() {
  await screen.findByRole('option', { name: 'Dona Sintética' })
  await userEvent.type(screen.getByLabelText('Motivo'), 'Cardiologista')
  await userEvent.type(screen.getByLabelText('Data e hora'), '2030-01-10T14:00')
}

/** O aviso visível (o Radix também repete o texto numa região só para leitor de tela). */
const avisoVisivel = (texto: string) => screen.queryAllByText(texto).find(el => el.closest('li'))

// Digitação caractere a caractere (userEvent) é lenta em máquina carregada; folga só de tempo.
describe('Agenda: feedback visual (E3.1)', { timeout: 15000 }, () => {
  beforeEach(() => { vi.clearAllMocks() })

  it('agendar mostra o aviso de sucesso e limpa o formulário', async () => {
    responder()
    mockPost.mockResolvedValue({ data: {} } as any)
    abrir()
    await preencherAgendamento()
    await userEvent.click(screen.getByRole('button', { name: 'Agendar' }))

    await waitFor(() => expect(avisoVisivel('Agendamento salvo.')).toBeTruthy())
    expect(mockPost).toHaveBeenCalledTimes(1)
    expect((screen.getByLabelText('Motivo') as HTMLInputElement).value).toBe('')
    expect(screen.getByRole('button', { name: 'Agendar' })).toBeEnabled()
  })

  it('o botão fica desabilitado enquanto envia; clique repetido não duplica o agendamento', async () => {
    responder()
    const envio = adiada<unknown>()
    mockPost.mockReturnValue(envio.promessa as any)
    abrir()
    await preencherAgendamento()
    await userEvent.click(screen.getByRole('button', { name: 'Agendar' }))

    const emCurso = await screen.findByRole('button', { name: 'Agendando…' })
    expect(emCurso).toBeDisabled()
    expect(emCurso).toHaveAttribute('aria-busy', 'true')
    await userEvent.click(emCurso)
    expect(mockPost).toHaveBeenCalledTimes(1)
    expect(avisoVisivel('Agendamento salvo.')).toBeUndefined()

    envio.resolver({ data: {} })
    await waitFor(() => expect(avisoVisivel('Agendamento salvo.')).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Agendar' })).toBeEnabled()
    expect(mockPost).toHaveBeenCalledTimes(1)
  })

  it('em erro, mostra a mensagem do servidor, sem aviso de sucesso, e mantém o que foi digitado', async () => {
    responder()
    mockPost.mockRejectedValue({ response: { status: 409, data: { detail: 'Já existe um compromisso neste horário.' } } })
    abrir()
    await preencherAgendamento()
    await userEvent.click(screen.getByRole('button', { name: 'Agendar' }))

    expect((await screen.findByRole('alert')).textContent).toContain('Já existe um compromisso neste horário.')
    expect(avisoVisivel('Agendamento salvo.')).toBeUndefined()
    expect(screen.queryByRole('button', { name: 'Fechar aviso' })).toBeNull()
    expect((screen.getByLabelText('Motivo') as HTMLInputElement).value).toBe('Cardiologista')
    expect(screen.getByRole('button', { name: 'Agendar' })).toBeEnabled()
  })

  it('cancelar: Confirmar desabilita durante o envio, o diálogo fecha e o aviso aparece', async () => {
    responder([EVENTO])
    const envio = adiada<unknown>()
    mockPost.mockReturnValue(envio.promessa as any)
    abrir('/agenda')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancelar' }))
    await userEvent.type(await screen.findByLabelText('Por que foi cancelado?'), 'Família remarcou')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))

    const emCurso = await screen.findByRole('button', { name: 'Enviando…' })
    expect(emCurso).toBeDisabled()
    await userEvent.click(emCurso)
    expect(mockPost).toHaveBeenCalledTimes(1)
    expect(mockPost).toHaveBeenCalledWith('/agenda/e/cancelar', { texto: 'Família remarcou' })

    envio.resolver({ data: {} })
    await waitFor(() => expect(avisoVisivel('Agendamento cancelado.')).toBeTruthy())
    await waitFor(() => expect(screen.queryByLabelText('Por que foi cancelado?')).toBeNull())
  })

  it('concluir mostra o aviso de concluído', async () => {
    responder([EVENTO])
    mockPost.mockResolvedValue({ data: {} } as any)
    abrir('/agenda')
    await userEvent.click(await screen.findByRole('button', { name: 'Concluir' }))
    await userEvent.type(await screen.findByLabelText('Qual foi o resultado?'), 'Exames normais')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))

    await waitFor(() => expect(avisoVisivel('Agendamento concluído.')).toBeTruthy())
    expect(mockPost).toHaveBeenCalledWith('/agenda/e/concluir', { texto: 'Exames normais' })
  })

  it('cancelar com erro: o diálogo continua aberto com a mensagem e não há aviso de sucesso', async () => {
    responder([EVENTO])
    mockPost.mockRejectedValue({ response: { status: 409, data: { detail: 'Este agendamento já foi encerrado.' } } })
    abrir('/agenda')
    await userEvent.click(await screen.findByRole('button', { name: 'Cancelar' }))
    await userEvent.type(await screen.findByLabelText('Por que foi cancelado?'), 'Família remarcou')
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }))

    const dialogo = await screen.findByRole('dialog')
    await waitFor(() => expect(dialogo.textContent).toContain('Este agendamento já foi encerrado.'))
    expect(screen.getByLabelText('Por que foi cancelado?')).toHaveValue('Família remarcou')
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeEnabled()
    expect(avisoVisivel('Agendamento cancelado.')).toBeUndefined()
  })
})
