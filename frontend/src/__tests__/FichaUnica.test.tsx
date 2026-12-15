import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { FuncionarioFormModal } from '../components/equipe/FuncionarioFormModal'
import { conselhoDaProfissao } from '../types/equipe'
import { api } from '../services/api'
import type { Funcionario, Perfil, User } from '../types/equipe'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPut = vi.mocked(api.put)

const ANDRE: Funcionario = { id: 'f1', ilpi_id: 'i1', usuario_id: 'u1', nome: 'André', situacao: 'ativo' } as Funcionario
const USUARIO: User = { id: 'u1', nome: 'André', email: 'a@x', ativo: true, is_superuser: false, exige_troca_senha: false,
  perfis: [{ id: 'p-sem', nome: 'Sem permissões QA' }] }
const PERFIS: Perfil[] = [
  { id: 'p-sem', ilpi_id: 'i1', nome: 'Sem permissões QA', chave: 'qa', descricao: null, escopo: 'ilpi', situacao: 'ativo' },
  { id: 'p-med', ilpi_id: 'i1', nome: 'Médico', chave: 'medico', descricao: null, escopo: 'ilpi', situacao: 'ativo' },
]

describe('#385 E2.6: ficha única', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockGet.mockResolvedValue({ data: [{ funcionario_id: 'f1', funcionario_nome: 'André', situacao: 'ativo', categoria: null }] } as any)
    mockPut.mockResolvedValue({ data: {} } as any)
  })

  it('conselho vem da profissão, sem depender do nome exato', () => {
    expect(conselhoDaProfissao('Enfermeira')).toBe('COREN')
    expect(conselhoDaProfissao('Técnica de enfermagem')).toBe('COREN')
    expect(conselhoDaProfissao('médica')).toBe('CRM')
    expect(conselhoDaProfissao('Cuidador(a)')).toBeNull()
  })

  it('Enfermagem na lista pede COREN e preenche o conselho', async () => {
    const user = userEvent.setup()
    render(<FuncionarioFormModal open onClose={() => {}} onSubmit={vi.fn()} />)
    await user.selectOptions(screen.getByLabelText('Profissão'), 'Enfermeiro(a)')
    expect(screen.getByLabelText('Conselho *')).toHaveValue('COREN')
    expect(screen.getByLabelText('Nº COREN *')).toBeRequired()
    await user.selectOptions(screen.getByLabelText('Profissão'), 'Cuidador(a)')
    expect(screen.queryByLabelText('Conselho *')).toBeNull()
  })

  it('o Gestor troca o perfil do André para Médico sem gerar senha', async () => {
    const user = userEvent.setup()
    const aoTrocar = vi.fn()
    render(<FuncionarioFormModal open onClose={() => {}} onSubmit={vi.fn()} funcionario={ANDRE} usuario={USUARIO}
                                 perfis={PERFIS} podeCategoria podePerfil aoTrocarPerfil={aoTrocar} />)
    const grupo = within(screen.getByRole('group', { name: 'Acesso e categoria' }))
    expect(grupo.getByLabelText('Perfil de acesso')).toHaveValue('p-sem')
    expect(grupo.getByRole('button', { name: 'Trocar perfil' })).toBeDisabled()
    await user.selectOptions(grupo.getByLabelText('Perfil de acesso'), 'p-med')
    await user.click(grupo.getByRole('button', { name: 'Trocar perfil' }))
    expect(mockPut).toHaveBeenCalledWith('/usuarios/u1/perfil', { perfil_id: 'p-med' })
    expect(await grupo.findByText(/Perfil trocado/)).toBeInTheDocument()
    expect(aoTrocar).toHaveBeenCalled()
    expect(screen.queryByText(/Senha temporária/i)).toBeNull()

    // Categoria em lista, gravada na hora.
    const categoria = await grupo.findByLabelText('Categoria no dimensionamento')
    await user.selectOptions(categoria, 'enfermeiro')
    await waitFor(() => expect(mockPut).toHaveBeenCalledWith('/dimensionamento/categorias/f1', { categoria: 'enfermeiro' }))
  })

  it('sem permissão, a ficha não oferece troca de perfil nem categoria', () => {
    render(<FuncionarioFormModal open onClose={() => {}} onSubmit={vi.fn()} funcionario={ANDRE} usuario={USUARIO} perfis={PERFIS} />)
    expect(screen.queryByRole('group', { name: 'Acesso e categoria' })).toBeNull()
  })
})
