import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router'
import { Medicacao } from '../pages/Medicacao'
import { PermissoesProvider } from '../context/PermissoesContext'
import { api } from '../services/api'

// M9: ciclo completo da prescrição pela tela, com o cliente HTTP mockado.
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

const TODAS = [
  'medicamentos:ler', 'medicamentos:criar', 'prescricoes:ler', 'prescricoes:criar',
  'prescricoes:atualizar', 'doses_previstas:ler',
]

const BASE = {
  residente_id: 'res-1', medicamento_id: 'med-1', prescritor: 'Dr Externo', prescritor_nome: 'Dr Externo',
  prescritor_categoria: 'Médico', prescritor_conselho: 'CRM', prescritor_numero: '123', prescritor_uf: 'SP',
  dose: '1', unidade: 'cp', via: 'oral', frequencia: null, inicio: '2026-10-27', orientacoes: null,
  medicamento_snapshot: { nome: 'Losartana' },
}

let prescricoes: any[] = []
let alergias: any[] = []
let residentes: any[] = []

function montar(permissoes: string[], rota = '/residentes/res-1/medicacao') {
  mockGet.mockImplementation((url: string) => {
    const r = (data: unknown) => Promise.resolve({ data } as any)
    if (url === '/context/permissoes' || url.includes('permissoes')) return r({ permissoes })
    if (url === '/residentes/') return r(residentes)
    if (url === '/medicamentos/') return r([{ id: 'med-1', nome: 'Losartana', situacao: 'ativo' }])
    if (url === '/prescricoes/') return r(prescricoes)
    if (url === '/alergias/') return r(alergias)
    if (url === '/doses-previstas/') return r([
      { id: 'd1', residente_id: 'res-1', prescricao_id: 'p-ativa', previsto_em: '2026-10-27T11:00:00Z', situacao: 'prevista', pendente: true },
    ])
    throw new Error(`URL inesperada: ${url}`)
  })
  return render(
    <PermissoesProvider>
      <MemoryRouter initialEntries={[rota]}>
        <Routes>
          <Route path="/residentes/:id/medicacao" element={<Medicacao />} />
          <Route path="/medicacao" element={<Medicacao />} />
        </Routes>
      </MemoryRouter>
    </PermissoesProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  prescricoes = []
  alergias = []
  residentes = [{ id: 'res-1', nome: 'Maria Silva' }]
})

describe('Medicacao (M9)', () => {
  it('cria rascunho sem digitar prescritor (E2.1: é quem prescreve) e ativa com horários fixos', async () => {
    const user = userEvent.setup()
    mockPost.mockImplementation((url: string) => {
      if (url === '/prescricoes/') {
        prescricoes = [{ ...BASE, id: 'p-1', situacao: 'rascunho' }]
        return Promise.resolve({ data: prescricoes[0] } as any)
      }
      if (url === '/prescricoes/p-1/ativar') {
        prescricoes = [{ ...BASE, id: 'p-1', situacao: 'ativa', programacao: { id: 'g', horarios: ['08:00', '20:00'], timezone: 'America/Sao_Paulo', vigencia_inicio: '2026-10-27T00:00:00Z', situacao: 'ativa' } }]
        return Promise.resolve({ data: prescricoes[0] } as any)
      }
      throw new Error(url)
    })
    montar(TODAS)
    await user.click(await screen.findByRole('button', { name: 'Nova prescrição' }))
    const form = screen.getByRole('form', { name: 'Nova prescrição' })
    await user.selectOptions(within(form).getByLabelText('Medicamento'), 'med-1')
    expect(within(form).queryByLabelText('Prescritor')).toBeNull()
    expect(within(form).getByText(/O prescritor é você/)).toBeInTheDocument()
    await user.type(within(form).getByLabelText('Dose'), '1')
    await user.type(within(form).getByLabelText('Unidade'), 'cp')
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/', expect.objectContaining({
      residente_id: 'res-1', medicamento_id: 'med-1', dose: '1', unidade: 'cp', via: 'oral',
    })))
    const enviado = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(enviado).not.toHaveProperty('prescritor_nome')
    expect(enviado).not.toHaveProperty('frequencia')
    expect(enviado).not.toHaveProperty('ilpi_id')
    expect(await screen.findByText('Rascunho de prescrição criado.')).toBeInTheDocument()

    const rascunhos = await screen.findByRole('region', { name: 'Rascunhos' })
    await user.click(within(rascunhos).getByRole('button', { name: 'Ativar' }))
    await user.type(within(rascunhos).getByLabelText(/Horários fixos/), '20:00, 08:00')
    await user.click(within(rascunhos).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-1/ativar', expect.objectContaining({
      horarios: ['08:00', '20:00'], timezone: expect.any(String), vigencia_inicio: expect.any(String),
    })))
    const ativas = await screen.findByRole('region', { name: 'Ativas' })
    expect(within(ativas).getByText('Horários: 08:00, 20:00')).toBeInTheDocument()
  })

  it('E3.4 (D62): Cancelar tira o erro da tela e limpa o formulário; o resumo sai dos horários atuais', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-5', situacao: 'ativa', frequencia: '4 vezes ao dia',
      programacao: { id: 'g', horarios: ['06:00', '10:00', '14:00', '18:00', '22:00'], timezone: 'America/Sao_Paulo', vigencia_inicio: '2026-10-27T00:00:00Z', situacao: 'ativa' } }]
    mockPost.mockRejectedValue({ response: { status: 422, data: { detail: [{ type: 'value_error', msg: 'Por enquanto o sistema só aceita horários fixos.' }] } } })
    montar(TODAS)
    const ativas = await screen.findByRole('region', { name: 'Ativas' })
    expect(within(ativas).getByText(/5 vezes ao dia/)).toBeInTheDocument()
    expect(within(ativas).queryByText(/4 vezes ao dia/)).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Nova prescrição' }))
    let form = screen.getByRole('form', { name: 'Nova prescrição' })
    await user.selectOptions(within(form).getByLabelText('Medicamento'), 'med-1')
    await user.type(within(form).getByLabelText('Dose'), '1')
    await user.type(within(form).getByLabelText('Unidade'), 'cp')
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))
    expect(await screen.findByText('Por enquanto o sistema só aceita horários fixos.')).toBeInTheDocument()

    await user.click(within(form).getByRole('button', { name: 'Cancelar' }))
    expect(screen.queryByText('Por enquanto o sistema só aceita horários fixos.')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Nova prescrição' }))
    form = screen.getByRole('form', { name: 'Nova prescrição' })
    expect((within(form).getByLabelText('Dose') as HTMLInputElement).value).toBe('')
    expect((within(form).getByLabelText('Medicamento') as HTMLSelectElement).value).toBe('')
  })

  it('suspende, encerra e substitui exigindo motivo', async () => {
    const user = userEvent.setup()
    prescricoes = [
      { ...BASE, id: 'p-ativa', situacao: 'ativa', programacao: { id: 'g', horarios: ['08:00'], timezone: 'UTC', vigencia_inicio: 'x', situacao: 'ativa' } },
    ]
    mockPost.mockResolvedValue({ data: {} } as any)
    montar(TODAS)
    const ativas = await screen.findByRole('region', { name: 'Ativas' })

    await user.click(within(ativas).getByRole('button', { name: 'Suspender' }))
    expect(within(ativas).getByLabelText('Motivo')).toBeRequired()
    await user.type(within(ativas).getByLabelText('Motivo'), 'Hipotensão')
    await user.click(within(ativas).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-ativa/suspender', { motivo: 'Hipotensão' }))

    await user.click(await within(ativas).findByRole('button', { name: 'Encerrar' }))
    await user.type(within(ativas).getByLabelText('Motivo'), 'Fim do tratamento')
    await user.click(within(ativas).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-ativa/encerrar', { motivo: 'Fim do tratamento' }))

    await user.click(await within(ativas).findByRole('button', { name: 'Substituir' }))
    const dose = within(ativas).getByLabelText('Nova dose')
    await user.clear(dose)
    await user.type(dose, '2')
    await user.type(within(ativas).getByLabelText('Motivo'), 'Ajuste de dose')
    await user.click(within(ativas).getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/prescricoes/p-ativa/substituir', expect.objectContaining({
      motivo: 'Ajuste de dose',
      programacao: expect.objectContaining({ horarios: ['08:00'] }),
      prescricao: expect.objectContaining({ residente_id: 'res-1', medicamento_id: 'med-1', dose: '2' }),
    })))
  })

  it('E3.1 (D62): substituir com sucesso fecha o formulário, confirma e mostra a nova versão', async () => {
    const user = userEvent.setup()
    const prog = { id: 'g', horarios: ['08:00'], timezone: 'UTC', vigencia_inicio: 'x', situacao: 'ativa' }
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa', programacao: prog }]
    mockPost.mockImplementation(async () => {
      prescricoes = [
        { ...BASE, id: 'p-ativa', situacao: 'substituida', motivo_substituicao: 'Ajuste de dose', programacao: prog },
        { ...BASE, id: 'p-nova', situacao: 'ativa', dose: '2', anterior_id: 'p-ativa', programacao: prog },
      ]
      return { data: {} } as any
    })
    montar(TODAS)
    const ativas = await screen.findByRole('region', { name: 'Ativas' })
    // Rede lenta: a consulta depois do sucesso demora; o formulário fecha mesmo assim.
    let liberar: () => void = () => {}
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string) => url === '/prescricoes/'
      ? new Promise(res => { liberar = () => res({ data: prescricoes }) }) : original(url)) as any)
    await user.click(within(ativas).getByRole('button', { name: 'Substituir' }))
    const dose = within(ativas).getByLabelText('Nova dose')
    await user.clear(dose)
    await user.type(dose, '2')
    await user.type(within(ativas).getByLabelText('Motivo'), 'Ajuste de dose')
    await user.click(within(ativas).getByRole('button', { name: 'Confirmar' }))
    expect(await screen.findByText('Prescrição substituída por nova versão.')).toBeTruthy()
    await waitFor(() => expect(screen.queryByLabelText('Nova dose')).toBeNull())
    expect(screen.queryByLabelText('Motivo')).toBeNull()
    liberar()
    expect(await screen.findByRole('region', { name: /Substitu/ })).toBeTruthy()
  })

  it('E3.2/E3.3 (7.2, 7.X3): 403 nas prescrições mostra só a negativa, sem "Nenhuma prescrição" nem "Tentar"', async () => {
    montar(['residentes:ler', 'doses_previstas:ler'])
    mockGet.mockImplementation(((url: string) => {
      if (url.includes('permissoes')) return Promise.resolve({ data: { permissoes: ['residentes:ler'] } })
      if (url === '/prescricoes/') return Promise.reject({ response: { status: 403, data: { detail: { code: 'PERMISSION_DENIED', message: 'Permissão não autorizada' } } } })
      return Promise.resolve({ data: url === '/residentes/' ? residentes : [] })
    }) as any)
    expect(await screen.findByText('Seu perfil não acessa a Medicação. Fale com a coordenação.')).toBeInTheDocument()
    expect(screen.queryByText(/ainda não tem prescrições/)).toBeNull()
    expect(screen.queryByText('Permissão não autorizada')).toBeNull()
    expect(screen.queryByRole('button', { name: /Tentar/ })).toBeNull()
  })

  it('E3.2 (D67): doses do dia mostram "Carregando" antes de responder, nunca "Nenhuma dose prevista"', async () => {
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }]
    montar(TODAS)
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string) => url === '/doses-previstas/' ? new Promise(() => {}) : original(url)) as any)
    expect(await screen.findByText('Carregando doses…')).toBeInTheDocument()
    expect(screen.queryByText('Nenhuma dose prevista para hoje.')).toBeNull()
  })

  it('mostra as doses do dia; sem permissão de administração, sem ações', async () => {
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }]
    montar(TODAS)
    const grade = await screen.findByRole('region', { name: 'Doses de hoje' })
    expect(await within(grade).findByText(/Losartana 1 cp/)).toBeInTheDocument()
    // Pós-QA E5.8: pendente depois do horário aparece como Atrasada (antes, "Prevista").
    expect(within(grade).getByText('Atrasada')).toBeInTheDocument()
    expect(within(grade).queryByRole('button')).toBeNull()
  })

  it('sem permissão de escrita, não oferece criar nem transições', async () => {
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }, { ...BASE, id: 'p-r', situacao: 'rascunho' }]
    montar(['prescricoes:ler', 'medicamentos:ler'])
    expect(await screen.findByRole('region', { name: 'Ativas' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Nova prescrição' })).toBeNull()
    for (const nome of ['Ativar', 'Suspender', 'Encerrar', 'Substituir']) {
      expect(screen.queryByRole('button', { name: nome })).toBeNull()
    }
    expect(screen.queryByRole('region', { name: 'Doses de hoje' })).toBeNull()
    expect(mockGet).not.toHaveBeenCalledWith('/doses-previstas/', expect.anything())
  })

  it('em /medicacao pede o residente antes de listar', async () => {
    const user = userEvent.setup()
    montar(TODAS, '/medicacao')
    expect(await screen.findByText('Escolha um residente')).toBeInTheDocument()
    await user.selectOptions(await screen.findByLabelText('Residente'), 'res-1')
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/prescricoes/', { params: { residente_id: 'res-1', limit: 500 } }))
  })
})

// #345: alerta de alergia/duplicidade na ativação. Dados sintéticos.
describe('Medicacao (#345 alertas)', () => {
  const ALERTA = { tipo: 'alergia', chave: 'alergia:a1', referencia_id: 'a1', texto: 'Alergia registrada a Losartana (gravidade: grave).', requer_confirmacao: true }
  const INFO = { tipo: 'duplicidade', chave: 'rascunho:p-9', referencia_id: 'p-9', texto: 'Há um rascunho de Losartana.', requer_confirmacao: false }
  const pendente = (alertas: unknown[]) => Promise.reject({ response: { status: 409, data: { detail: {
    code: 'MEDICACAO_ALERTA_PENDENTE', message: 'Há alerta', alertas } } } })

  async function abrirAtivacao(user: ReturnType<typeof userEvent.setup>) {
    const rascunhos = await screen.findByRole('region', { name: 'Rascunhos' })
    await user.click(within(rascunhos).getByRole('button', { name: 'Ativar' }))
    await user.type(within(rascunhos).getByLabelText(/Horários fixos/), '08:00')
    await user.click(within(rascunhos).getByRole('button', { name: 'Confirmar' }))
    return rascunhos
  }

  it('alerta pendente pede justificativa e reenvia com as chaves', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-1', situacao: 'rascunho' }]
    let chamadas = 0
    mockPost.mockImplementation(((url: string) => {
      if (url !== '/prescricoes/p-1/ativar') throw new Error(url)
      chamadas += 1
      return chamadas === 1 ? pendente([ALERTA, INFO]) : Promise.resolve({ data: {} })
    }) as any)
    montar([...TODAS, 'prescricoes:confirmar_alerta'])
    const rascunhos = await abrirAtivacao(user)

    const caixa = await within(rascunhos).findByRole('alert', { name: 'Alertas da prescrição' })
    expect(within(caixa).getByText(ALERTA.texto)).toBeInTheDocument()
    expect(within(caixa).getByText(/Há um rascunho de Losartana\. \(só informativo\)/)).toBeInTheDocument()
    expect(within(caixa).getByText(/não cobre classe nem reatividade cruzada/)).toBeInTheDocument()
    expect(screen.queryByText('Há alerta')).toBeNull()
    const confirmar = within(rascunhos).getByRole('button', { name: 'Confirmar mesmo assim' })
    expect(confirmar).toBeDisabled()
    await user.type(within(rascunhos).getByLabelText('Justificativa para seguir mesmo assim'), 'Médico avaliou')
    await user.click(confirmar)
    await waitFor(() => expect(mockPost).toHaveBeenLastCalledWith('/prescricoes/p-1/ativar', expect.objectContaining({
      horarios: ['08:00'], confirmacoes: ['alergia:a1'], justificativa_alerta: 'Médico avaliou',
    })))
    expect(await screen.findByText('Prescrição ativada.')).toBeInTheDocument()
  })

  it('sem prescricoes:confirmar_alerta vê o alerta, mas não confirma', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-1', situacao: 'rascunho' }]
    mockPost.mockImplementation((() => pendente([ALERTA])) as any)
    montar(TODAS)
    const rascunhos = await abrirAtivacao(user)
    expect(await within(rascunhos).findByText(ALERTA.texto)).toBeInTheDocument()
    expect(within(rascunhos).getByText(/Você não pode confirmar este alerta/)).toBeInTheDocument()
    expect(within(rascunhos).queryByLabelText('Justificativa para seguir mesmo assim')).toBeNull()
    expect(within(rascunhos).queryByRole('button', { name: /Confirmar/ })).toBeNull()
  })

  it('rascunho criado mostra os avisos; o medicamento cadastrado no catálogo entra na prescrição', async () => {
    const user = userEvent.setup()
    mockPost.mockImplementation(((url: string, corpo: any) => {
      if (url === '/medicamentos/') return Promise.resolve({ data: { id: 'med-2', situacao: 'ativo', ...corpo } })
      if (url === '/prescricoes/') {
        prescricoes = [{ ...BASE, id: 'p-1', situacao: 'rascunho' }]
        return Promise.resolve({ data: { ...prescricoes[0], alertas: [ALERTA] } })
      }
      if (url === '/prescricoes/p-1/ativar') {
        prescricoes = [{ ...BASE, id: 'p-1', situacao: 'ativa' }]
        return Promise.resolve({ data: {} })
      }
      throw new Error(url)
    }) as any)
    montar(TODAS)
    // #462: o cadastro fica no catálogo, no topo; a prescrição só orienta.
    await user.click(await screen.findByRole('button', { name: 'Cadastrar medicamento' }))
    const cadastro = screen.getByRole('form', { name: 'Cadastrar medicamento' })
    await user.type(within(cadastro).getByLabelText('Nome'), 'Novalgina')
    expect(within(cadastro).getByText(/Sem princípio ativo/)).toBeInTheDocument()
    await user.type(within(cadastro).getByLabelText('Princípio ativo'), ' Dipirona ')
    expect(within(cadastro).queryByText(/Sem princípio ativo/)).toBeNull()
    await user.click(within(cadastro).getByRole('button', { name: 'Cadastrar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/medicamentos/', { nome: 'Novalgina', principio_ativo: 'Dipirona' }))
    expect(await screen.findByText('Novalgina cadastrado no catálogo.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Nova prescrição' }))
    const form = screen.getByRole('form', { name: 'Nova prescrição' })
    expect(within(form).getByText('Medicamento fora da lista? Cadastre no catálogo, no topo da tela.')).toBeInTheDocument()
    expect(within(form).queryByLabelText('Cadastrar medicamento')).toBeNull()
    await user.selectOptions(within(form).getByLabelText('Medicamento'), 'med-2')

    await user.type(within(form).getByLabelText('Dose'), '1')
    await user.type(within(form).getByLabelText('Unidade'), 'cp')
    await user.click(within(form).getByRole('button', { name: 'Salvar rascunho' }))
    expect(await screen.findByText('Atenção antes de ativar:')).toBeInTheDocument()
    expect(screen.getByText(ALERTA.texto)).toBeInTheDocument()

    // #349: depois de ativado, o rascunho deixa de existir e o aviso some.
    await abrirAtivacao(user)
    expect(await screen.findByText('Prescrição ativada.')).toBeInTheDocument()
    expect(screen.queryByText('Atenção antes de ativar:')).toBeNull()
  })

  // #462: catálogo fora da prescrição (A + M1).
  const ENFERMAGEM = ['medicamentos:ler', 'medicamentos:criar', 'prescricoes:ler', 'doses_previstas:ler']
  const MEDICO = ['medicamentos:ler', 'prescricoes:ler', 'prescricoes:criar', 'prescricoes:atualizar']

  it('Enfermagem cadastra no catálogo sem poder prescrever, mesmo sem residente escolhido', async () => {
    const user = userEvent.setup()
    mockPost.mockImplementation(((url: string, corpo: any) => {
      if (url === '/medicamentos/') return Promise.resolve({ data: { id: 'med-9', situacao: 'ativo', ...corpo } })
      throw new Error(url)
    }) as any)
    montar(ENFERMAGEM, '/medicacao')
    await user.click(await screen.findByRole('button', { name: 'Cadastrar medicamento' }))
    expect(screen.queryByRole('button', { name: 'Nova prescrição' })).toBeNull()
    const cadastro = screen.getByRole('form', { name: 'Cadastrar medicamento' })
    await user.type(within(cadastro).getByLabelText('Nome'), ' Metformina ')
    await user.type(within(cadastro).getByLabelText('Concentração'), '500 mg')
    await user.type(within(cadastro).getByLabelText('Princípio ativo'), 'metformina')
    await user.click(within(cadastro).getByRole('button', { name: 'Cadastrar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/medicamentos/',
      { nome: 'Metformina', concentracao: '500 mg', principio_ativo: 'metformina' }))
    expect(await screen.findByText('Metformina 500 mg cadastrado no catálogo.')).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Cadastrar medicamento' })).toBeNull()
  })

  it('E3.6: medicamento repetido mostra a mensagem do backend e mantém o formulário', async () => {
    const user = userEvent.setup()
    const mensagem = "'Metformina 500 mg' já está no catálogo. Use o cadastro existente."
    mockPost.mockRejectedValue({ response: { status: 409, data: { detail: { code: 'MEDICAMENTO_DUPLICADO', message: mensagem } } } })
    montar(ENFERMAGEM)
    await user.click(await screen.findByRole('button', { name: 'Cadastrar medicamento' }))
    const cadastro = screen.getByRole('form', { name: 'Cadastrar medicamento' })
    await user.type(within(cadastro).getByLabelText('Nome'), 'METFORMINA 500 MG')
    await user.click(within(cadastro).getByRole('button', { name: 'Cadastrar' }))
    expect(await within(cadastro).findByText(mensagem)).toBeInTheDocument()
    expect(within(cadastro).getByLabelText('Nome')).toHaveValue('METFORMINA 500 MG')
    expect(screen.queryByText(/cadastrado no catálogo/)).toBeNull()
  })

  it('Médico prescreve sem cadastrar: vê a orientação e não o cadastro (M1)', async () => {
    const user = userEvent.setup()
    montar(MEDICO)
    await user.click(await screen.findByRole('button', { name: 'Nova prescrição' }))
    expect(screen.queryByRole('button', { name: 'Cadastrar medicamento' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Catálogo de medicamentos' })).toBeNull()
    const form = screen.getByRole('form', { name: 'Nova prescrição' })
    expect(within(form).getByText('Medicamento fora da lista? Peça à Enfermagem ou à RT para cadastrar.')).toBeInTheDocument()
  })

  it('sem medicamentos:criar não há cadastro no catálogo', async () => {
    montar(['medicamentos:ler', 'prescricoes:ler'])
    expect(await screen.findByText('Nenhuma prescrição')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cadastrar medicamento' })).toBeNull()
  })

  it('mostra as alergias do residente com alergias:ler', async () => {
    alergias = [{ id: 'a1', residente_id: 'res-1', tipo: 'medicamento', substancia: 'Dipirona', gravidade: 'grave',
                  reacao: null, autor_id: 'u', created_at: '2026-12-01T10:00:00Z', inativada_em: null,
                  inativada_por: null, motivo_inativacao: null, ativa: true }]
    montar([...TODAS, 'alergias:ler'])
    const secao = await screen.findByRole('region', { name: 'Alergias do residente' })
    expect(await within(secao).findByText('Dipirona (grave)')).toBeInTheDocument()
  })
})

// #349: anotação antiga de alergia (texto livre) na tela de Medicação. Dados sintéticos.
describe('Medicacao (#349 anotação antiga de alergia)', () => {
  const ANOTACAO = 'camarão e talvez dipirona (sintético)'

  it('sem alergia estruturada, mostra a anotação antiga como não estruturada', async () => {
    residentes = [{ id: 'res-1', nome: 'Maria Silva', alergias: `  ${ANOTACAO}  ` }]
    montar([...TODAS, 'alergias:ler'])
    const secao = await screen.findByRole('region', { name: 'Alergias do residente' })
    expect(await within(secao).findByText(
      `sem registro estruturado. Anotação anterior, não estruturada: "${ANOTACAO}"`)).toBeInTheDocument()
    expect(within(secao).queryByText(/não informadas/)).toBeNull()
  })

  it('com alergia estruturada, mostra só a fonte oficial', async () => {
    residentes = [{ id: 'res-1', nome: 'Maria Silva', alergias: ANOTACAO }]
    alergias = [{ id: 'a1', residente_id: 'res-1', tipo: 'medicamento', substancia: 'Dipirona', gravidade: 'grave',
                  reacao: null, autor_id: 'u', created_at: '2026-12-01T10:00:00Z', inativada_em: null,
                  inativada_por: null, motivo_inativacao: null, ativa: true }]
    montar([...TODAS, 'alergias:ler'])
    const secao = await screen.findByRole('region', { name: 'Alergias do residente' })
    expect(await within(secao).findByText('Dipirona (grave)')).toBeInTheDocument()
    expect(within(secao).queryByText(/Anotação anterior/)).toBeNull()
  })

  it('sem nenhuma das duas, continua "não informadas."', async () => {
    montar([...TODAS, 'alergias:ler'])
    const secao = await screen.findByRole('region', { name: 'Alergias do residente' })
    expect(await within(secao).findByText('não informadas.')).toBeInTheDocument()
  })
})

describe('E2.7 (#387): motivo de cada mudança no card', () => {
  it('card encerrado mostra o motivo do encerramento (não o da suspensão) e a justificativa do alerta', async () => {
    prescricoes = [{
      ...BASE, id: 'p-enc', situacao: 'encerrada', motivo_suspensao: 'Vômitos', motivo_encerramento: 'Fim do tratamento',
      alertas_confirmados: [{ texto: 'Alergia a dipirona', justificativa: 'Reação leve, avaliada', confirmado_por_nome: 'Dra. Paula', confirmado_em: null }],
    }, {
      ...BASE, id: 'p-sub', situacao: 'substituida', motivo_substituicao: 'Ajuste de dose',
    }]
    montar(TODAS)
    expect(await screen.findByText('Motivo do encerramento: Fim do tratamento')).toBeInTheDocument()
    expect(screen.queryByText('Motivo do encerramento: Vômitos')).toBeNull()
    expect(screen.getByText(/Alerta confirmado: Alergia a dipirona Justificativa: Reação leve, avaliada \(Dra\. Paula\)/)).toBeInTheDocument()
    expect(screen.getByText('Motivo da substituição: Ajuste de dose')).toBeInTheDocument()
  })
})

// Pós-QA E5.8: a mesma lista de doses do Meu Plantão, com registrar e corrigir no cartão.
describe('Medicacao — doses do dia no mesmo cartão do plantão (E5.8)', () => {
  const ADM = [...TODAS, 'administracoes:ler', 'administracoes:criar', 'administracoes:corrigir']
  const DOSES = [
    { id: 'd1', residente_id: 'res-1', prescricao_id: 'p-ativa', previsto_em: '2026-10-27T11:00:00Z', situacao: 'prevista', pendente: false },
    { id: 'd2', residente_id: 'res-1', prescricao_id: 'p-ativa', previsto_em: '2099-10-27T23:00:00Z', situacao: 'prevista', pendente: true },
  ]
  const FEITA = { id: 'a1', residente_id: 'res-1', dose_prevista_id: 'd1', resultado: 'administrada', ocorrido_em: '2026-10-27T11:05:00Z',
    quantidade_realizada: 1, executor_nome: 'Juliana Sintetica', estornado_em: null }

  function comDoses() {
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: unknown) => {
      if (url === '/doses-previstas/') return Promise.resolve({ data: DOSES } as any)
      if (url === '/administracoes/') return Promise.resolve({ data: [FEITA] } as any)
      return original(url, cfg as any)
    }) as any)
  }

  it('realizada mostra quem e quando, com Corrigir; pendente tem só Registrar', async () => {
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }]
    montar(ADM)
    comDoses()
    const grade = await screen.findByRole('region', { name: 'Doses de hoje' })
    expect(await within(grade).findByText(/^Feita .* por Juliana Sintetica$/)).toBeInTheDocument()
    expect(within(grade).getByText('Prevista')).toBeInTheDocument()
    expect(within(grade).getAllByRole('button', { name: /^Corrigir/ })).toHaveLength(1)
    expect(within(grade).getAllByRole('button', { name: /^Registrar/ })).toHaveLength(1)
    expect(mockGet).toHaveBeenCalledWith('/administracoes/', { params: expect.objectContaining({ residente_id: 'res-1', limit: 500 }) })
  })

  it('Registrar abre o mesmo diálogo do plantão e grava a administração', async () => {
    const user = userEvent.setup()
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }]
    montar(ADM)
    comDoses()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    const grade = await screen.findByRole('region', { name: 'Doses de hoje' })
    await user.click(await within(grade).findByRole('button', { name: /^Registrar/ }))
    const dialogo = within(await screen.findByRole('dialog', { name: 'Registrar administração' }))
    expect(dialogo.getByLabelText('Dose a registrar').textContent).toContain('Losartana')
    await user.selectOptions(dialogo.getByLabelText('Resultado'), 'recusada')
    await user.type(dialogo.getByPlaceholderText('Justificativa (obrigatória)'), 'Recusou')
    await user.click(dialogo.getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/administracoes/', expect.objectContaining({
      dose_prevista_id: 'd2', resultado: 'recusada', justificativa: 'Recusou' })))
    // Revalidação 16/12: a recusa não é "Administração registrada.".
    expect(await screen.findByText('Recusa registrada.')).toBeInTheDocument()
    expect(screen.queryByText('Administração registrada.')).toBeNull()
  })

  it('revalidação 16/12 (E1.5): dose anulada volta a pendente com a etiqueta "Anulada"', async () => {
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }]
    montar(ADM)
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: unknown) => {
      if (url === '/doses-previstas/') return Promise.resolve({ data: [{ ...DOSES[0], pendente: true }] } as any)
      if (url === '/administracoes/') return Promise.resolve({ data: [{ ...FEITA, estornado_em: '2026-10-27T11:10:00Z',
        motivo_estorno: 'Registrado na residente errada', anulada: true, estornado_por_nome: 'Paula Sintetica' }] } as any)
      return original(url, cfg as any)
    }) as any)
    const grade = await screen.findByRole('region', { name: 'Doses de hoje' })
    // R5 (#489): quem anulou e quando.
    expect(await within(grade).findByText(/^Anulada .*\d{2}:\d{2} por Paula Sintetica$/)).toBeInTheDocument()
    expect(within(grade).getByText('Atrasada')).toBeInTheDocument()
    expect(within(grade).getAllByRole('button', { name: /^Registrar/ })).toHaveLength(1)
    expect(within(grade).queryByRole('button', { name: /^Corrigir/ })).toBeNull()
  })

  it('#489: dose pausada por internação não é "Atrasada" e segue registrável', async () => {
    prescricoes = [{ ...BASE, id: 'p-ativa', situacao: 'ativa' }]
    montar(ADM)
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: unknown) => {
      if (url === '/doses-previstas/') return Promise.resolve({ data: [{ ...DOSES[0], pendente: true, pausada_internacao: true }] } as any)
      if (url === '/administracoes/') return Promise.resolve({ data: [] } as any)
      return original(url, cfg as any)
    }) as any)
    const grade = await screen.findByRole('region', { name: 'Doses de hoje' })
    expect(await within(grade).findByText('Pausada (internação)')).toBeInTheDocument()
    expect(within(grade).queryByText('Atrasada')).toBeNull()
    expect(within(grade).getAllByRole('button', { name: /^Registrar/ })).toHaveLength(1)
  })

  it('revalidação 16/12: dose cancelada da versão substituída não se mistura à da vigente', async () => {
    prescricoes = [{ ...BASE, id: 'p-velha', situacao: 'substituida', dose: '1' }, { ...BASE, id: 'p-ativa', situacao: 'ativa', dose: '2' }]
    montar(ADM)
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string, cfg?: unknown) => {
      if (url === '/doses-previstas/') return Promise.resolve({ data: [
        { id: 'dv', residente_id: 'res-1', prescricao_id: 'p-velha', previsto_em: '2099-10-27T23:00:00Z', situacao: 'cancelada', pendente: false },
        { ...DOSES[1] },
      ] } as any)
      if (url === '/administracoes/') return Promise.resolve({ data: [] } as any)
      return original(url, cfg as any)
    }) as any)
    const grade = await screen.findByRole('region', { name: 'Doses de hoje' })
    expect(await within(grade).findByText('Prevista')).toBeInTheDocument()
    expect(within(grade).queryByText('Cancelada')).toBeNull()
  })
})
