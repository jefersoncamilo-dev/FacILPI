import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { Residentes } from '../pages/Residentes'
import { AlergiasResidente } from '../components/prontuario/AlergiasResidente'
import { ResidenteCabecalho } from '../components/prontuario/ResidenteCabecalho'
import { resumoAlergias, type Alergia } from '../services/alergias'
import { api } from '../services/api'
import { contextApi } from '../services/context'

// #344: alergias estruturadas. Dados sintéticos, nenhum dado real.
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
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

function alergia(parcial: Partial<Alergia>): Alergia {
  return {
    id: 'al-1', residente_id: 'r1', tipo: 'medicamento', substancia: 'Dipirona', gravidade: 'grave', reacao: null,
    autor_id: 'u1', created_at: '2026-12-04T10:00:00Z', inativada_em: null, inativada_por: null,
    motivo_inativacao: null, ativa: true, ...parcial,
  }
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPermissoes.mockReset()
})

function renderSecao(props: Partial<Parameters<typeof AlergiasResidente>[0]> = {}) {
  const aoMudar = vi.fn()
  render(
    <AlergiasResidente residenteId="r1" todas={[]} erro={false} podeRegistrar podeInativar aoMudar={aoMudar} {...props} />,
  )
  return { aoMudar }
}

describe('#344 seção de alergias do prontuário', () => {
  it('sem registro diz "não informadas" e mostra o texto antigo como anotação separada', () => {
    renderSecao({ legado: 'dipirona (texto antigo)' })
    expect(screen.getByText('Alergias não informadas.')).toBeTruthy()
    expect(screen.getByText('Anotação anterior (texto livre, não estruturada)')).toBeTruthy()
    expect(screen.getByText('dipirona (texto antigo)')).toBeTruthy()
  })

  it('E1.7: a alergia mostra quem registrou e quando', () => {
    renderSecao({ todas: [alergia({ autor_nome: 'Enf. Ana Lima' })] })
    expect(screen.getByText(/^Registrado por Enf\. Ana Lima em \d{2}\/12\/2026/)).toBeTruthy()
  })

  it('registra alergia sem enviar tenant nem autor', async () => {
    mockPost.mockResolvedValue({ data: alergia({}) } as any)
    const { aoMudar } = renderSecao()
    const user = userEvent.setup()
    const botao = screen.getByRole('button', { name: 'Registrar alergia' })
    expect((botao as HTMLButtonElement).disabled).toBe(true)
    await user.type(screen.getByLabelText('Substância'), '  Dipirona ')
    await user.selectOptions(screen.getByLabelText('Gravidade'), 'grave')
    await user.click(botao)
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/alergias/', {
      residente_id: 'r1', tipo: 'medicamento', substancia: 'Dipirona', gravidade: 'grave', reacao: undefined,
    }))
    expect(aoMudar).toHaveBeenCalled()
    expect(await screen.findByText('Alergia registrada.')).toBeTruthy()
  })

  it('"nega alergias conhecidas" é um registro explícito', async () => {
    mockPost.mockResolvedValue({ data: alergia({ tipo: 'nenhuma_conhecida', substancia: null, gravidade: null }) } as any)
    renderSecao()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Nega alergias conhecidas' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/alergias/', { residente_id: 'r1', tipo: 'nenhuma_conhecida' }))
  })

  it('inativar exige motivo; histórico fica visível', async () => {
    mockPost.mockResolvedValue({ data: alergia({ ativa: false }) } as any)
    renderSecao({ todas: [alergia({}), alergia({ id: 'al-0', substancia: 'Latex', ativa: false, inativada_em: '2026-12-01T10:00:00Z', motivo_inativacao: 'Registro duplicado' })] })
    const user = userEvent.setup()
    const ativas = screen.getByRole('list', { name: 'Alergias ativas' })
    expect(within(ativas).getByText('Dipirona')).toBeTruthy()
    expect(within(ativas).queryByText('Latex')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Inativar Dipirona' }))
    const confirmar = screen.getByRole('button', { name: 'Confirmar inativação' })
    expect((confirmar as HTMLButtonElement).disabled).toBe(true)
    await user.type(screen.getByLabelText('Motivo da inativação'), 'Registrada no residente errado')
    await user.click(confirmar)
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/alergias/al-1/inativar', { motivo: 'Registrada no residente errado' }))
    await user.click(screen.getByRole('button', { name: 'Ver histórico (1)' }))
    expect(screen.getByText(/Registro duplicado/)).toBeTruthy()
  })

  it('sem permissão de escrita não há formulário nem botão de inativar', () => {
    renderSecao({ todas: [alergia({})], podeRegistrar: false, podeInativar: false })
    expect(screen.queryByRole('form', { name: 'Registrar alergia' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Inativar/ })).toBeNull()
    expect(screen.getByText('Dipirona')).toBeTruthy()
  })
})

describe('#344 cabeçalho e lista', () => {
  const RES = { id: 'r1', nome: 'Ana Sintética', situacao: 'Ativo', data_nascimento: '1940-05-10', alergias: 'texto antigo' }

  it('cabeçalho prefere a fonte estruturada; sem ela, rotula o texto antigo', () => {
    const { rerender } = render(<ResidenteCabecalho residente={RES} alergias={[alergia({}), alergia({ id: 'b', substancia: 'Camarão', gravidade: 'leve', tipo: 'alimento' })]} />)
    expect(screen.getByText('Dipirona (grave), Camarão')).toBeTruthy()
    expect(screen.queryByText('texto antigo')).toBeNull()
    rerender(<ResidenteCabecalho residente={RES} alergias={[]} />)
    expect(screen.getByText('Alergias (anotação anterior):')).toBeTruthy()
    expect(screen.getByText('texto antigo')).toBeTruthy()
    rerender(<ResidenteCabecalho residente={RES} alergias={[alergia({ tipo: 'nenhuma_conhecida', substancia: null, gravidade: null })]} />)
    expect(screen.getByText('Nega alergias conhecidas')).toBeTruthy()
    // Sem alergias:ler (ex.: Administrativo): nada estruturado, sem erro; o texto antigo segue a leitura do residente.
    rerender(<ResidenteCabecalho residente={RES} alergias={undefined} />)
    expect(screen.getByText('Alergias (anotação anterior):')).toBeTruthy()
    expect(screen.queryByText('Nega alergias conhecidas')).toBeNull()
  })

  it('enquanto a fonte oficial carrega, o cabeçalho não mostra o texto antigo', () => {
    const { rerender } = render(<ResidenteCabecalho residente={RES} alergias={undefined} alergiasCarregando />)
    expect(screen.queryByText('texto antigo')).toBeNull()
    expect(screen.queryByText(/anotação anterior/)).toBeNull()
    rerender(<ResidenteCabecalho residente={RES} alergias={[alergia({})]} />)
    expect(screen.getByText('Dipirona (grave)')).toBeTruthy()
  })

  it('resumo de alergias', () => {
    expect(resumoAlergias([])).toBe('')
    expect(resumoAlergias([alergia({ gravidade: 'moderada' })])).toBe('Dipirona')
  })

  function renderLista(permissoes: string[]) {
    mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', ilpi_id: 'ilpi1', permissoes } } as any)
    mockGet.mockImplementation(((url: string) => Promise.resolve({
      data: url === '/residentes/' ? [RES, { id: 'r2', nome: 'Bia Sintética', situacao: 'Ativo', data_nascimento: '1941-01-01' }]
        : url === '/alergias/' ? [alergia({})] : [],
    })) as any)
    return render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/residentes']}>
          <PermissoesProvider>
            <Routes><Route path="/residentes" element={<Residentes />} /></Routes>
          </PermissoesProvider>
        </MemoryRouter>
      </AuthProvider>,
    )
  }

  it('lista mostra a alergia estruturada com alergias:ler', async () => {
    renderLista(['residentes:ler', 'alergias:ler'])
    expect(await screen.findByText('Alergias: Dipirona (grave)')).toBeTruthy()
    expect(screen.queryByText(/texto antigo/)).toBeNull()
    expect(mockGet).toHaveBeenCalledWith('/alergias/', expect.anything())
  })

  it('lista não pisca a anotação anterior enquanto a fonte oficial carrega', async () => {
    let liberar: (v: unknown) => void = () => {}
    mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', ilpi_id: 'ilpi1', permissoes: ['residentes:ler', 'alergias:ler'] } } as any)
    mockGet.mockImplementation(((url: string) => url === '/alergias/'
      ? new Promise(r => { liberar = r })
      : Promise.resolve({ data: url === '/residentes/' ? [RES] : [] })) as any)
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/residentes']}>
          <PermissoesProvider>
            <Routes><Route path="/residentes" element={<Residentes />} /></Routes>
          </PermissoesProvider>
        </MemoryRouter>
      </AuthProvider>,
    )
    expect(await screen.findByText('Ana Sintética')).toBeTruthy()
    await waitFor(() => expect(mockGet.mock.calls.some(([url]) => url === '/alergias/')).toBe(true))
    expect(screen.queryByText(/anotação anterior/)).toBeNull()
    liberar({ data: [alergia({ residente_id: 'r1' })] })
    expect(await screen.findByText('Alergias: Dipirona (grave)')).toBeTruthy()
  })

  it('sem alergias:ler não consulta a fonte e só mostra a anotação rotulada', async () => {
    renderLista(['residentes:ler'])
    expect(await screen.findByText('Alergias (anotação anterior): texto antigo')).toBeTruthy()
    expect(mockGet.mock.calls.some(([url]) => url === '/alergias/')).toBe(false)
  })
})
