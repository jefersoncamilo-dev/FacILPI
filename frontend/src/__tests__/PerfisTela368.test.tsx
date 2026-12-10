import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { PerfilFormModal } from '../components/equipe/PerfilFormModal'
import { agruparPorArea, chaveDoNome, ehClinica } from '../lib/catalogoPermissoes'
import { rotuloModulo } from '../lib/rotulos'
import { api } from '../services/api'
import type { Perfil, Permissao } from '../types/equipe'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const perm = (chave: string, descricao: string | null = null): Permissao => {
  const [modulo, acao] = chave.split(':')
  return { id: chave, modulo: modulo.split('.')[0], acao: modulo.includes('.') ? `${modulo.split('.')[1]}_${acao}` : acao, chave, descricao }
}
const CATALOGO = [
  perm('usuarios:ler'), perm('residentes:ler', 'Ver os residentes.'), perm('alertas:ler'),
  perm('sinais_vitais:ler'), perm('sinais_vitais:criar', 'Registrar sinais vitais.'),
  perm('multidisciplinar.fisioterapia:ler'), perm('prescricoes:criar', 'Registrar uma prescrição.'),
]
const ENFERMAGEM: Perfil = { id: 'p-enf', ilpi_id: 'i1', nome: 'Enfermagem', chave: 'enfermagem', descricao: 'Assistência.', escopo: 'ilpi', situacao: 'ativo' }
const ADMIN: Perfil = { ...ENFERMAGEM, id: 'p-adm', nome: 'Administrador da ILPI', chave: 'ilpi_admin', descricao: null }

function responde(dados: unknown) {
  mockGet.mockResolvedValue({ data: dados } as any)
}
const lista = (chaves: string[]) => chaves.map(c => ({ ...perm(c), editavel: true }))

beforeEach(() => vi.clearAllMocks())

describe('#368 — catálogo por área e módulo', () => {
  it('agrupa na ordem do menu, com nomes legíveis e área multidisciplinar dentro de Cuidado', () => {
    const areas = agruparPorArea(CATALOGO)
    expect(areas.map(a => a.label)).toEqual(['Hoje', 'Residentes', 'Cuidado', 'Medicamentos e estoque', 'Equipe'])
    const cuidado = areas.find(a => a.id === 'cuidado')!
    expect(cuidado.modulos.map(m => m.label)).toEqual(['Sinais vitais', 'Fisioterapia'])
    expect(cuidado.modulos[0].itens.map(i => i.label)).toEqual(['Ver', 'Cadastrar'])
    expect(ehClinica({ chave: 'sinais_vitais:criar' })).toBe(true)
    expect(ehClinica({ chave: 'sinais_vitais:ler' })).toBe(false)
    expect(ehClinica({ chave: 'usuarios:criar' })).toBe(false)
  })

  it('todo módulo do catálogo tem nome legível (nenhum cai no fallback)', () => {
    const modulos = ['administracoes', 'admissoes', 'agenda', 'alergias', 'alertas', 'auditoria', 'ausencias', 'avaliacoes',
      'configuracoes', 'dimensionamento', 'documentos', 'doses_previstas', 'escala', 'estoque', 'execucoes', 'familiares',
      'financeiro', 'funcionarios', 'grau_dependencia', 'ilpis', 'intercorrencias', 'medicamentos', 'ocorrencias',
      'passagem_plantao', 'perfis', 'permissoes', 'pia', 'planos_cuidados', 'plantao', 'portal_familia', 'prescricoes',
      'programacoes', 'quartos_leitos', 'residentes', 'sinais_vitais', 'usuarios',
      'multidisciplinar.enfermagem', 'multidisciplinar.fisioterapia', 'multidisciplinar.nutricao',
      'multidisciplinar.psicologia', 'multidisciplinar.servico_social']
    for (const m of modulos) expect(rotuloModulo(m)).not.toBe(m.replace(/_/g, ' '))
  })

  it('gera a chave do perfil a partir do nome', () => {
    expect(chaveDoNome('Enfermeiro Chefe — Noite')).toBe('enfermeiro_chefe_noite')
    expect(chaveDoNome('Técnico de Enfermagem')).toBe('tecnico_de_enfermagem')
  })
})

describe('#368 — edição do perfil', () => {
  it('não mostra chave técnica, mostra o selo e pede confirmação ao conceder permissão clínica', async () => {
    const user = userEvent.setup()
    responde({ perfil_id: 'p-enf', permissoes: lista(['residentes:ler', 'sinais_vitais:ler']), editavel: true, perfil_padrao: true, perfil_sistema: false })
    const onSubmitPermissoes = vi.fn(async () => {})
    render(<PerfilFormModal open perfil={ENFERMAGEM} permissoes={CATALOGO} allPerfis={[]} onClose={vi.fn()}
      onSubmitPerfil={vi.fn()} onSubmitPermissoes={onSubmitPermissoes} />)
    expect(await screen.findByText('Perfil padrão')).toBeTruthy()
    await waitFor(() => expect(screen.getAllByRole('checkbox').length).toBe(CATALOGO.length))
    expect(screen.queryByText(/sinais_vitais|enfermagem:|Chave/)).toBeNull()
    const registrar = screen.getByText('Registrar sinais vitais.').closest('label')!
    expect(within(registrar).getByText('Clínica')).toBeTruthy()
    await user.click(within(registrar).getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Salvar permissões' }))
    expect(onSubmitPermissoes).not.toHaveBeenCalled()
    expect(screen.getByText('Confirme as permissões clínicas')).toBeTruthy()
    expect(screen.getByText(/Sinais vitais: Registrar sinais vitais\./)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Confirmar e salvar' }))
    expect(onSubmitPermissoes).toHaveBeenCalledWith('p-enf', ['residentes:ler', 'sinais_vitais:ler', 'sinais_vitais:criar'])
  })

  it('marcar tudo concede o módulo inteiro', async () => {
    const user = userEvent.setup()
    responde({ perfil_id: 'p-enf', permissoes: lista(['usuarios:ler']), editavel: true, perfil_padrao: false, perfil_sistema: false })
    render(<PerfilFormModal open perfil={ENFERMAGEM} permissoes={CATALOGO} allPerfis={[]} onClose={vi.fn()}
      onSubmitPerfil={vi.fn()} onSubmitPermissoes={vi.fn()} />)
    await user.click(await screen.findByRole('button', { name: 'Marcar tudo em Sinais vitais' }))
    expect(screen.getByText('2 de 2')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Limpar em Sinais vitais' })).toBeTruthy()
  })

  it('perfil do sistema abre só para leitura, com o nome de Gestor', async () => {
    responde({ perfil_id: 'p-adm', permissoes: lista(['usuarios:ler', 'prescricoes:criar']), editavel: false, perfil_padrao: true, perfil_sistema: true })
    render(<PerfilFormModal open perfil={ADMIN} permissoes={CATALOGO} allPerfis={[]} onClose={vi.fn()}
      onSubmitPerfil={vi.fn()} onSubmitPermissoes={vi.fn()} />)
    expect(await screen.findByText('Perfil do sistema')).toBeTruthy()
    expect(screen.getAllByText('Gestor / Administrador da ILPI').length).toBeGreaterThan(0)
    expect(screen.queryByText('Administrador da ILPI')).toBeNull()
    expect(screen.queryByText('Edição indisponível nesta tela')).toBeNull()
    expect(screen.queryByRole('checkbox')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Salvar permissões' })).toBeNull()
  })
})
