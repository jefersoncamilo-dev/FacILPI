import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { Auditoria } from '../pages/Auditoria'
import { api } from '../services/api'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn() } }
})
const mockGet = vi.mocked(api.get)

describe('Auditoria', () => {
  beforeEach(() => vi.clearAllMocks())

  it('lista registros com autor', async () => {
    mockGet.mockResolvedValue({ data: [{ id: 'a', acao: 'residente.criado', entidade: 'residentes', registro_id: null, usuario_nome: 'Ana Sintética', valores_anteriores: null, valores_posteriores: null, created_at: '2026-11-06T10:00:00Z' }] } as any)
    render(<MemoryRouter><Auditoria /></MemoryRouter>)
    expect(await screen.findByText('residente.criado')).toBeTruthy() // sem rótulo (versão antiga): mostra o código
    expect(screen.getByText(/Ana Sintética/)).toBeTruthy()
  })

  it('E2.7: ação legível, detalhes com nomes e filtros por texto, pessoa, residente e período', async () => {
    const user = userEvent.setup()
    mockGet.mockImplementation((url: string) => Promise.resolve({
      data: url === '/auditoria/pessoas' ? [{ id: 'u1', nome: 'Enf. Carla' }] : [{
        id: 'a', acao: 'sinais_vitais.criar', acao_rotulo: 'Sinais vitais: criação', entidade: 'sinais_vitais',
        registro_id: 's1', usuario_nome: 'Enf. Carla', valores_anteriores: null, valores_posteriores: '{}',
        created_at: '2026-11-06T10:00:00Z',
        detalhes: [
          { campo: 'residente_id', rotulo: 'Residente', antes: null, depois: 'Maria Sintética' },
          { campo: 'pressao_sistolica', rotulo: 'Pressão sistólica', antes: null, depois: 184 },
        ],
      }],
    } as any))
    render(<MemoryRouter><Auditoria /></MemoryRouter>)
    expect(await screen.findByText('Sinais vitais: criação')).toBeTruthy()
    expect(screen.queryByText('sinais_vitais.criar')).toBeNull()
    expect(screen.getByText('Maria Sintética')).toBeTruthy()
    expect(screen.getByText('184')).toBeTruthy()

    await user.type(screen.getByLabelText('Ação'), 'estornar')
    await user.selectOptions(await screen.findByLabelText('Pessoa'), 'u1')
    await user.type(screen.getByLabelText('Residente'), 'maria')
    await user.type(screen.getByLabelText('De'), '2026-11-01')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))
    const params = (mockGet.mock.calls.at(-1)![1] as any).params
    expect(params).toMatchObject({ texto: 'estornar', usuario_id: 'u1', residente: 'maria' })
    expect(params.de).toMatch(/^2026-11-01T0[23]:00:00/)
  })

  it('403 mostra sem acesso', async () => {
    let negar: (e: unknown) => void = () => {}
    mockGet.mockImplementation(((url: string) => url === '/auditoria/'
      ? new Promise((_, rej) => { negar = rej }) : Promise.reject({ response: { status: 403 } })) as any)
    render(<MemoryRouter><Auditoria /></MemoryRouter>)
    // E3.2 (D62): nada da tela (nem os filtros) antes de saber se há acesso.
    expect(screen.queryByLabelText('Ação')).toBeNull()
    negar({ response: { status: 403 } })
    expect(await screen.findByText('Seu perfil não acessa a auditoria. Fale com a coordenação.')).toBeTruthy()
  })
})
