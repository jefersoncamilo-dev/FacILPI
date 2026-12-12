import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MedicosResidente } from '../components/prontuario/MedicosResidente'
import { api } from '../services/api'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const VINCULO = { id: 'v1', residente_id: 'r1', funcionario_id: 'f1', medico_nome: 'Dra. Paula', situacao: 'ativo', criado_em: null, encerrado_em: null }

describe('#383 E2.2: médicos que acompanham a residente', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockGet.mockImplementation((url: string) => Promise.resolve({
      data: url === '/vinculos-medicos/medicos'
        ? [{ funcionario_id: 'f1', nome: 'Dra. Paula' }, { funcionario_id: 'f2', nome: 'Dr. Rui' }]
        : [VINCULO],
    } as any))
    mockPost.mockResolvedValue({ data: {} } as any)
  })

  it('quem edita vê o vinculado, vincula outro médico e encerra', async () => {
    const user = userEvent.setup()
    render(<MedicosResidente residenteId="r1" podeEditar />)
    expect(await screen.findByText('Dra. Paula')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/vinculos-medicos/', { params: { residente_id: 'r1' } })
    // Só oferece quem ainda não acompanha.
    const select = await screen.findByLabelText('Vincular médico')
    await waitFor(() => expect(Array.from((select as HTMLSelectElement).options).map(o => o.textContent)).toEqual(['Selecione…', 'Dr. Rui']))
    await user.selectOptions(select, 'f2')
    await user.click(screen.getByRole('button', { name: 'Vincular' }))
    expect(mockPost).toHaveBeenCalledWith('/vinculos-medicos/', { residente_id: 'r1', funcionario_id: 'f2' })
    await user.click(screen.getByRole('button', { name: 'Encerrar vínculo' }))
    expect(mockPost).toHaveBeenCalledWith('/vinculos-medicos/v1/encerrar')
  })

  it('quem só lê vê os médicos sem ações', async () => {
    render(<MedicosResidente residenteId="r1" podeEditar={false} />)
    expect(await screen.findByText('Dra. Paula')).toBeInTheDocument()
    expect(screen.queryByRole('button')).toBeNull()
    expect(mockGet).not.toHaveBeenCalledWith('/vinculos-medicos/medicos')
  })
})
