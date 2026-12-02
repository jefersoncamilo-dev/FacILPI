import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router'
import { ResidenteProntuario } from '../pages/ResidenteProntuario'
import { EstornarSaidaModal } from '../components/residentes/EstornarSaidaModal'
import { api } from '../services/api'

// #308: "Desfazer saída" só para residente que saiu e para quem tem residentes:estornar_saida.
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})

let permitidas = new Set<string>()
vi.mock('../context/PermissoesContext', async () => {
  const actual = await vi.importActual<typeof import('../context/PermissoesContext')>('../context/PermissoesContext')
  return { ...actual, usePermissoesOuPadrao: () => ({ status: 'sem_provider', pode: (k?: string) => !k || permitidas.has(k) }) }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

function residente(situacao: string) {
  return { id: 'r1', nome: 'Maria da Silva', situacao, data_nascimento: '1940-05-10', sexo: 'F' }
}

function telaCom(situacao: string) {
  let atual = residente(situacao)
  mockGet.mockImplementation(async (url: string) => {
    if (url === '/residentes/r1') return { data: atual } as any
    if (url.includes('/prontuario')) return { data: { items: [], next_cursor: null, has_more: false } } as any
    return { data: [] } as any
  })
  render(
    <MemoryRouter initialEntries={['/residentes/r1']}>
      <Routes>
        <Route path="/residentes/:id" element={<ResidenteProntuario />} />
      </Routes>
    </MemoryRouter>,
  )
  return { voltarAtivo: () => { atual = residente('Ativo') } }
}

beforeEach(() => {
  vi.clearAllMocks()
  permitidas = new Set(['residentes:ler', 'residentes:registrar_saida', 'residentes:estornar_saida'])
})

describe('Desfazer saída na ficha do residente (#308)', () => {
  it('residente que saiu + permissão: desfaz com motivo e a ficha volta a Ativo', async () => {
    const tela = telaCom('Falecido')
    mockPost.mockImplementation(async () => { tela.voltarAtivo(); return { data: {} } as any })
    await userEvent.click(await screen.findByRole('button', { name: 'Desfazer saída' }))
    expect(screen.queryByRole('button', { name: 'Registrar saída' })).toBeNull()

    const dialogo = await screen.findByRole('dialog')
    await userEvent.type(dialogo.querySelector('textarea')!, 'Registrada no residente errado')
    await userEvent.click(screen.getAllByRole('button', { name: 'Desfazer saída' }).at(-1)!)

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/residentes/r1/saida/estornar', { motivo: 'Registrada no residente errado' }))
    expect(await screen.findByText(/Saída desfeita\. O residente voltou a ficar ativo/)).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Registrar saída' })).toBeTruthy()
  })

  it('sem residentes:estornar_saida não oferece desfazer', async () => {
    permitidas.delete('residentes:estornar_saida')
    telaCom('Transferido')
    expect(await screen.findByText('Maria da Silva')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Desfazer saída' })).toBeNull()
  })

  it('residente ativo não tem saída para desfazer', async () => {
    telaCom('Ativo')
    expect(await screen.findByRole('button', { name: 'Registrar saída' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Desfazer saída' })).toBeNull()
  })
})

describe('EstornarSaidaModal', () => {
  it('exige motivo e mostra o erro do servidor sem fechar', async () => {
    const onEstornado = vi.fn()
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'O residente não tem saída vigente para estornar' } } })
    render(<EstornarSaidaModal open onClose={vi.fn()} onEstornado={onEstornado} residente={{ id: 'r1', nome: 'Maria' }} />)

    await userEvent.click(screen.getByRole('button', { name: 'Desfazer saída' }))
    expect(screen.getByRole('alert').textContent).toBe('Informe o motivo para desfazer a saída.')
    expect(mockPost).not.toHaveBeenCalled()

    await userEvent.type(screen.getByLabelText('Motivo'), 'Engano')
    await userEvent.click(screen.getByRole('button', { name: 'Desfazer saída' }))
    expect(await screen.findByText('O residente não tem saída vigente para estornar')).toBeTruthy()
    expect(onEstornado).not.toHaveBeenCalled()
  })
})
