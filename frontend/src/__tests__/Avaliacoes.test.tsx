import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { Avaliacoes } from '../pages/Avaliacoes'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import { escalaCorrespondente, hojeLocal, previaEscala, situacaoValidade, type Escala } from '../services/avaliacoes'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn() } }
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

const avaliacao = (p: Record<string, unknown>) => ({
  residente_id: 'r1', tipo: 'Funcional', instrumento: null, respostas: null, pontuacao: null, classificacao: null,
  data: '2026-09-20T13:00:00Z', validade: null, observacoes: null, profissional: 'Enf. Carla Souza', created_at: null, ...p,
})
const AVALIACOES = [
  avaliacao({ id: 'a1', tipo: 'Funcional', instrumento: 'Katz', pontuacao: 4, classificacao: 'Grau II', validade: '2999-12-31',
    respostas: JSON.stringify({ banho: 'dependente', alimentacao: 'independente' }), origina_grau: true }),
  avaliacao({ id: 'a2', residente_id: 'r2', tipo: 'Risco de queda', validade: '2000-01-01', observacoes: 'Usa andador' }),
]
// Recorte do Katz do catálogo (#354): 2 itens bastam para o formulário e a prévia.
const KATZ: Escala = {
  codigo: 'katz', versao: '1', tipo: 'Funcional', instrumento: 'Katz', nome: 'Índice de Katz (AVD)',
  descricao: 'Um ponto por atividade feita sem ajuda.',
  itens: [
    { codigo: 'banho', texto: 'Banho', opcoes: [{ codigo: 'independente', texto: 'Independente', pontos: 1 }, { codigo: 'dependente', texto: 'Dependente', pontos: 0 }] },
    { codigo: 'vestir', texto: 'Vestir-se', opcoes: [{ codigo: 'independente', texto: 'Independente', pontos: 1 }, { codigo: 'dependente', texto: 'Dependente', pontos: 0 }] },
  ],
  faixas: [{ min: 0, max: 1, classificacao: 'Dependência importante' }, { min: 2, max: 2, classificacao: 'Independente' }],
  pontuacao_minima: 0, pontuacao_maxima: 2,
}
const ESCALAS = [KATZ]
const CALCULADA = avaliacao({
  id: 'c1', tipo: 'Funcional', instrumento: 'Katz', pontuacao: 1, classificacao: 'Dependência importante',
  respostas: JSON.stringify({ banho: 'independente', vestir: 'dependente' }),
  instrumento_codigo: 'katz', instrumento_versao: '1', escore_origem: 'calculado',
})
const RESIDENTES = [{ id: 'r1', nome: 'Antônia Ribeiro' }, { id: 'r2', nome: 'Benedito Carvalho' }]
const TUDO = ['avaliacoes:ler', 'avaliacoes:criar', 'avaliacoes:aplicar_katz', 'grau_dependencia:ler', 'grau_dependencia:criar', 'residentes:ler']

function responde({ avaliacoes = AVALIACOES as unknown, graus = [] as unknown, escalas = ESCALAS as unknown } = {}) {
  mockGet.mockImplementation((url: string) => {
    const de = (x: unknown) => (x instanceof Error || (x as any)?.response ? Promise.reject(x) : Promise.resolve({ data: x } as any))
    if (url === '/avaliacoes/') return de(avaliacoes)
    if (url === '/avaliacoes/instrumentos') return de(escalas)
    if (url === '/residentes/') return de(RESIDENTES)
    if (url === '/graus-dependencia/') return de(graus)
    throw new Error(`URL inesperada: ${url}`)
  })
}

function renderEm(rota = '/avaliacoes', permissoes = TUDO) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  return render(<AuthProvider><MemoryRouter initialEntries={[rota]}><PermissoesProvider><Avaliacoes /></PermissoesProvider></MemoryRouter></AuthProvider>)
}

const cartao = async (texto: string) => (await screen.findByText(texto)).closest('button') as HTMLElement

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
  responde()
})

describe('Avaliações — lista', () => {
  it('mostra o que foi registrado, sem calcular, e a validade pela data', async () => {
    renderEm()
    const katz = within(await cartao('Funcional · Katz'))
    expect(await katz.findByText('Antônia Ribeiro')).toBeTruthy()
    expect(katz.getByText(/Enf\. Carla Souza · pontuação informada: 4 · classificação: Grau II/)).toBeTruthy()
    expect(katz.getByText(/Válida até/)).toBeTruthy()
    expect(within(await cartao('Risco de queda')).getByText(/Vencida em/)).toBeTruthy()
  })

  it('validade usa a data local e não afirma nada sem data', () => {
    expect(hojeLocal(new Date(2026, 8, 25, 23, 30))).toBe('2026-09-25')
    expect(situacaoValidade('2026-09-25', '2026-09-25')).toBe('vigente')
    expect(situacaoValidade('2026-09-24', '2026-09-25')).toBe('vencida')
    expect(situacaoValidade(null)).toBeNull()
  })

  it('?residente= e busca restringem a lista', async () => {
    const user = userEvent.setup()
    renderEm('/avaliacoes?residente=r2')
    expect(await screen.findByText('Risco de queda')).toBeTruthy()
    expect(screen.queryByText('Funcional · Katz')).toBeNull()
    await user.selectOptions(screen.getByLabelText('Residente'), '')
    expect(await screen.findByText('Funcional · Katz')).toBeTruthy()
    await user.type(screen.getByLabelText('Buscar'), 'katz')
    expect(screen.queryByText('Risco de queda')).toBeNull()
  })

  it('403 e falha não viram "nenhuma avaliação"', async () => {
    responde({ avaliacoes: { response: { status: 403, data: { detail: 'x' } } } })
    const sem = renderEm()
    expect(await screen.findByText('Seu perfil não acessa as avaliações. Fale com a coordenação.')).toBeTruthy()
    sem.unmount()
    responde({ avaliacoes: new Error('rede') })
    renderEm()
    expect(await screen.findByText('Não foi possível carregar as avaliações')).toBeTruthy()
    expect(screen.queryByText('Nenhuma avaliação registrada')).toBeNull()
  })
})

describe('Avaliações — registro', () => {
  it('registra com texto aparado, pontuação com vírgula e sem data (o backend usa agora)', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: avaliacao({ id: 'a3', residente_id: 'r2' }) } as any)
    renderEm()
    await user.click(await screen.findByRole('button', { name: /Nova avaliação/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Benedito Carvalho' })
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r2')
    await user.selectOptions(dialog.getByLabelText('Escala'), 'livre')
    await user.type(dialog.getByLabelText('Tipo'), '  Cognitiva ')
    await user.type(dialog.getByLabelText('Pontuação informada (opcional)'), '18,5')
    await user.type(dialog.getByLabelText('Classificação (opcional)'), 'Leve')
    await user.click(dialog.getByRole('button', { name: 'Registrar avaliação' }))
    expect(mockPost).toHaveBeenCalledWith('/avaliacoes/', { residente_id: 'r2', tipo: 'Cognitiva', pontuacao: 18.5, classificacao: 'Leve' })
    expect(await screen.findByText('Avaliação registrada para Benedito Carvalho.')).toBeTruthy()
  })

  it('E3.1: a avaliação registrada aparece na hora, destacada, mesmo com a nova consulta lenta', async () => {
    const user = userEvent.setup()
    let consultas = 0
    mockGet.mockImplementation((url: string) => {
      if (url === '/avaliacoes/') return ++consultas === 1 ? Promise.resolve({ data: [] } as any) : new Promise(() => {})
      if (url === '/avaliacoes/instrumentos') return Promise.resolve({ data: ESCALAS } as any)
      if (url === '/residentes/') return Promise.resolve({ data: RESIDENTES } as any)
      if (url === '/graus-dependencia/') return Promise.resolve({ data: [] } as any)
      throw new Error(`URL inesperada: ${url}`)
    })
    mockPost.mockResolvedValueOnce({ data: avaliacao({ id: 'a9', residente_id: 'r2', tipo: 'Cognitiva' }) } as any)
    renderEm()
    expect(await screen.findByText('Nenhuma avaliação registrada')).toBeTruthy()
    await user.click(screen.getAllByRole('button', { name: /Nova avaliação/ })[0])
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Benedito Carvalho' })
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r2')
    await user.selectOptions(dialog.getByLabelText('Escala'), 'livre')
    await user.type(dialog.getByLabelText('Tipo'), 'Cognitiva')
    await user.click(dialog.getByRole('button', { name: 'Registrar avaliação' }))
    expect(await screen.findByText('Avaliação registrada para Benedito Carvalho.')).toBeTruthy()
    expect((await cartao('Cognitiva')).className).toContain('ring-2')
    expect(screen.queryByText('Nenhuma avaliação registrada')).toBeNull()
  })

  it('pontuação não numérica não é enviada; sem permissão de criar, não há botão', async () => {
    const user = userEvent.setup()
    const tela = renderEm()
    await user.click(await screen.findByRole('button', { name: /Nova avaliação/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Antônia Ribeiro' })
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r1')
    await user.selectOptions(dialog.getByLabelText('Escala'), 'livre')
    await user.type(dialog.getByLabelText('Tipo'), 'Funcional')
    await user.type(dialog.getByLabelText('Pontuação informada (opcional)'), 'abc')
    await user.click(dialog.getByRole('button', { name: 'Registrar avaliação' }))
    expect(await dialog.findByText('Pontuação deve ser um número.')).toBeTruthy()
    expect(mockPost).not.toHaveBeenCalled()
    tela.unmount()

    renderEm('/avaliacoes', ['avaliacoes:ler', 'residentes:ler'])
    expect(await screen.findByText('Funcional · Katz')).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('button', { name: /Nova avaliação/ })).toBeNull())
  })

  it('vindo da pendência da admissão, abre com residente, tipo e instrumento exatos', async () => {
    renderEm('/avaliacoes?residente=r1&novo=1&tipo=Nutricional&instrumento=MAN')
    const dialog = within(await screen.findByRole('dialog'))
    expect((dialog.getByLabelText('Tipo') as HTMLInputElement).value).toBe('Nutricional')
    expect((dialog.getByLabelText('Instrumento (opcional)') as HTMLInputElement).value).toBe('MAN')
    await waitFor(() => expect((dialog.getByLabelText('Residente') as HTMLSelectElement).value).toBe('r1'))
  })

  it('vindo do alerta de avaliação vencida (?id=), copia tipo e instrumento da vencida (M5)', async () => {
    responde({ avaliacoes: [...AVALIACOES, avaliacao({ id: 'a3', residente_id: 'r2', tipo: 'Cognitiva', instrumento: 'MEEM', validade: '2000-01-01' })] })
    renderEm('/avaliacoes?residente=r2&novo=1&id=a3')
    const dialog = within(await screen.findByRole('dialog'))
    expect((dialog.getByLabelText('Tipo') as HTMLInputElement).value).toBe('Cognitiva')
    expect((dialog.getByLabelText('Instrumento (opcional)') as HTMLInputElement).value).toBe('MEEM')
    await waitFor(() => expect((dialog.getByLabelText('Residente') as HTMLSelectElement).value).toBe('r2'))
  })

  it('?novo=1 sem permissão de criar não abre o formulário (M5)', async () => {
    renderEm('/avaliacoes?residente=r2&novo=1&id=a2', ['avaliacoes:ler', 'residentes:ler'])
    expect(await screen.findByText('Risco de queda')).toBeTruthy()
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

describe('Avaliações — detalhe e grau de dependência', () => {
  it('mostra respostas e confirma o grau só por decisão explícita, com a sugestão pré-selecionada', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: { id: 'g1', classificacao: 'Grau II' } } as any)
    renderEm()
    await user.click(await cartao('Funcional · Katz'))
    const dialog = within(await screen.findByRole('dialog'))
    expect(within(dialog.getByRole('region', { name: 'Respostas' })).getByText('dependente')).toBeTruthy()
    const grau = within(dialog.getByRole('region', { name: 'Grau de dependência' }))
    expect(await grau.findByText('Não definido')).toBeTruthy()
    expect(mockPost).not.toHaveBeenCalled()

    await user.click(grau.getByRole('button', { name: 'Confirmar grau a partir desta avaliação' }))
    expect((grau.getByLabelText('Grau confirmado') as HTMLSelectElement).value).toBe('Grau II')
    const confirmar = grau.getByRole('button', { name: 'Confirmar grau' })
    expect(confirmar).toHaveProperty('disabled', true)
    await user.type(grau.getByLabelText('Justificativa'), 'Katz 4, dependente para banho')
    await user.click(confirmar)
    expect(mockPost).toHaveBeenCalledWith('/graus-dependencia/', {
      residente_id: 'r1', avaliacao_id: 'a1', classificacao: 'Grau II', justificativa: 'Katz 4, dependente para banho', origem: 'avaliacao',
    })
    expect(await grau.findByText(/Grau de dependência confirmado: Grau II\./)).toBeTruthy()
  })

  it('com grau ativo, avisa a substituição; classificação fora dos graus oficiais não pré-seleciona', async () => {
    const user = userEvent.setup()
    // Katz antiga (escore informado): sem grau sugerido, a classificação livre não pré-seleciona.
    const katzAntiga = avaliacao({ id: 'a3', residente_id: 'r2', tipo: 'Funcional', instrumento: 'Katz', classificacao: 'Dependência importante', origina_grau: true })
    responde({ avaliacoes: [katzAntiga], graus: [{ id: 'g0', residente_id: 'r2', classificacao: 'Grau I', situacao: 'ativo', avaliacao_id: null, confirmado_em: '2026-08-01T10:00:00Z' }] })
    renderEm()
    await user.click(await cartao('Funcional · Katz'))
    const grau = within(within(await screen.findByRole('dialog')).getByRole('region', { name: 'Grau de dependência' }))
    expect(await grau.findByText(/Grau I · desde/)).toBeTruthy()
    await user.click(grau.getByRole('button', { name: 'Confirmar grau a partir desta avaliação' }))
    expect(grau.getByText(/o grau atual \(Grau I\) passa a “substituído”/)).toBeTruthy()
    expect((grau.getByLabelText('Grau confirmado') as HTMLSelectElement).value).toBe('')
  })

  it('E1.8: Katz calculada mostra o grau sugerido e a divergência pede confirmação explícita', async () => {
    const user = userEvent.setup()
    const katz = avaliacao({ ...CALCULADA, id: 'k4', origina_grau: true, grau_sugerido: 'Grau III', avd_dependentes: 4 })
    responde({ avaliacoes: [katz] })
    mockPost.mockResolvedValueOnce({ data: { id: 'g2', classificacao: 'Grau II' } } as any)
    renderEm()
    await user.click(await cartao('Funcional · Katz'))
    const grau = within(within(await screen.findByRole('dialog')).getByRole('region', { name: 'Grau de dependência' }))
    await user.click(await grau.findByRole('button', { name: 'Confirmar grau a partir desta avaliação' }))
    expect(grau.getByText(/4 atividades com dependência/)).toBeTruthy()
    expect((grau.getByLabelText('Grau confirmado') as HTMLSelectElement).value).toBe('Grau III')
    await user.selectOptions(grau.getByLabelText('Grau confirmado'), 'Grau II')
    expect(grau.getByText(/Grau II é diferente do grau sugerido pela Katz \(Grau III\)/)).toBeTruthy()
    await user.type(grau.getByLabelText('Justificativa'), 'Cognição preservada')
    const confirmar = grau.getByRole('button', { name: 'Confirmar grau' })
    expect(confirmar).toHaveProperty('disabled', true)
    await user.click(grau.getByLabelText('Confirmo Grau II mesmo assim'))
    await user.click(confirmar)
    expect(mockPost).toHaveBeenCalledWith('/graus-dependencia/', expect.objectContaining({
      classificacao: 'Grau II', ciente_divergencia: true, origem: 'avaliacao' }))
  })

  it('E1.8: avaliação que não é Katz (Lawton, risco de queda) não oferece confirmar grau', async () => {
    const user = userEvent.setup()
    renderEm()
    await user.click(await cartao('Risco de queda'))
    const grau = within(within(await screen.findByRole('dialog')).getByRole('region', { name: 'Grau de dependência' }))
    expect(await grau.findByText('Não definido')).toBeTruthy()
    expect(grau.queryByRole('button', { name: /Confirmar grau/ })).toBeNull()
  })

  it('sem permissão de confirmar, só leitura; sem permissão de ler grau, a seção não aparece', async () => {
    const user = userEvent.setup()
    const leitura = renderEm('/avaliacoes', ['avaliacoes:ler', 'grau_dependencia:ler', 'residentes:ler'])
    await user.click(await cartao('Funcional · Katz'))
    const grau = within(within(await screen.findByRole('dialog')).getByRole('region', { name: 'Grau de dependência' }))
    expect(await grau.findByText('Não definido')).toBeTruthy()
    expect(grau.queryByRole('button', { name: /Confirmar grau/ })).toBeNull()
    leitura.unmount()
    mockGet.mockClear()

    renderEm('/avaliacoes', ['avaliacoes:ler', 'residentes:ler'])
    await user.click(await cartao('Funcional · Katz'))
    const dialog = within(await screen.findByRole('dialog'))
    await waitFor(() => expect(dialog.queryByRole('region', { name: 'Grau de dependência' })).toBeNull())
    expect(mockGet).not.toHaveBeenCalledWith('/graus-dependencia/', expect.anything())
  })
})

describe('Avaliações — estorno (#339)', () => {
  it('estorna com motivo só com avaliacoes:corrigir; estornada fica marcada e sem confirmar grau', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: { estornado: {}, substituto: null } } as any)
    renderEm('/avaliacoes', [...TUDO, 'avaliacoes:corrigir'])
    await user.click(await cartao('Funcional · Katz'))
    const dialogo = await screen.findByRole('dialog')
    await user.click(within(dialogo).getByRole('button', { name: 'Estornar avaliação' }))
    await user.type(within(dialogo).getByLabelText('Motivo do estorno'), ' Pontuação errada ')
    await user.click(within(dialogo).getByRole('button', { name: 'Estornar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/avaliacoes/a1/estornar', { motivo: 'Pontuação errada' }))
    expect(await screen.findByText(/Avaliação estornada/)).toBeInTheDocument()
  })

  it('sem a permissão não oferece estorno; já estornada mostra motivo e esconde o grau', async () => {
    const user = userEvent.setup()
    responde({ avaliacoes: [{ ...AVALIACOES[0], estornado_em: '2026-09-21T10:00:00Z', motivo_estorno: 'Residente errado' }] })
    renderEm('/avaliacoes', [...TUDO, 'avaliacoes:corrigir'])
    const card = await cartao('Funcional · Katz')
    expect(within(card).getByText('Estornada')).toBeInTheDocument()
    expect(within(card).queryByText(/Válida até/)).toBeNull()
    await user.click(card)
    const dialogo = await screen.findByRole('dialog')
    expect(within(dialogo).getByText(/Motivo: Residente errado/)).toBeInTheDocument()
    expect(within(dialogo).queryByRole('button', { name: 'Estornar avaliação' })).toBeNull()
    expect(within(dialogo).queryByText('Grau de dependência oficial')).toBeNull()
  })

  it('sem avaliacoes:corrigir não há botão de estorno', async () => {
    const user = userEvent.setup()
    renderEm()
    await user.click(await cartao('Funcional · Katz'))
    const dialogo = await screen.findByRole('dialog')
    expect(within(dialogo).queryByRole('button', { name: 'Estornar avaliação' })).toBeNull()
  })

  it('versão correta: campos vêm preenchidos e vão no mesmo pedido, sem residente nem data', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValue({ data: { estornado: {}, substituto: {} } } as any)
    renderEm('/avaliacoes', [...TUDO, 'avaliacoes:corrigir'])
    await user.click(await cartao('Funcional · Katz'))
    const dialogo = within(await screen.findByRole('dialog'))
    await user.click(dialogo.getByRole('button', { name: 'Estornar avaliação' }))
    await user.type(dialogo.getByLabelText('Motivo do estorno'), 'Pontuação errada')
    await user.click(dialogo.getByRole('checkbox', { name: /Registrar também a avaliação correta/ }))
    const pontuacao = dialogo.getByLabelText('Pontuação')
    expect(pontuacao).toHaveValue('4')
    expect(dialogo.getByLabelText('Tipo')).toHaveValue('Funcional')
    await user.clear(pontuacao)
    await user.type(pontuacao, '5,5')
    await user.click(dialogo.getByRole('button', { name: 'Estornar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/avaliacoes/a1/estornar', {
      motivo: 'Pontuação errada',
      substituto: {
        tipo: 'Funcional', instrumento: 'Katz', pontuacao: 5.5, classificacao: 'Grau II', validade: '2999-12-31',
        respostas: AVALIACOES[0].respostas,
      },
    }))
    expect(await screen.findByText(/Avaliação estornada e versão correta registrada/)).toBeInTheDocument()
  })

  it('versão correta inválida não chama a API', async () => {
    const user = userEvent.setup()
    renderEm('/avaliacoes', [...TUDO, 'avaliacoes:corrigir'])
    await user.click(await cartao('Funcional · Katz'))
    const dialogo = within(await screen.findByRole('dialog'))
    await user.click(dialogo.getByRole('button', { name: 'Estornar avaliação' }))
    await user.type(dialogo.getByLabelText('Motivo do estorno'), 'x')
    await user.click(dialogo.getByRole('checkbox', { name: /Registrar também/ }))
    await user.clear(dialogo.getByLabelText('Tipo'))
    await user.click(dialogo.getByRole('button', { name: 'Estornar' }))
    expect(await dialogo.findByText('Informe o tipo da avaliação.')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })
})

describe('Avaliações — escalas do catálogo (#355)', () => {
  it('lista e detalhe dizem a origem do valor: calculada pelo sistema ou informada', async () => {
    const user = userEvent.setup()
    responde({ avaliacoes: [CALCULADA, AVALIACOES[0]] })
    renderEm()
    const cartoes = await screen.findAllByText('Funcional · Katz')
    expect(await screen.findByText(/pontuação calculada: 1 · classificação: Dependência importante/)).toBeTruthy()
    expect(screen.getByText(/pontuação informada: 4/)).toBeTruthy()

    await user.click(cartoes[0].closest('button') as HTMLElement)
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.getByText('Pontuação calculada pelo sistema')).toBeTruthy()
    expect(dialog.getByText('Índice de Katz (AVD), versão 1')).toBeTruthy()
    const respostas = within(dialog.getByRole('region', { name: 'Respostas' }))
    expect(respostas.getByText('Vestir-se')).toBeTruthy()
    expect(respostas.getByText('Dependente (0)')).toBeTruthy()
  })

  it('formulário por escala: prévia rotulada e envio só de código e respostas', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: CALCULADA } as any)
    renderEm()
    await user.click(await screen.findByRole('button', { name: /Nova avaliação/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Antônia Ribeiro' })
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r1')
    await user.selectOptions(dialog.getByLabelText('Escala'), 'katz')
    expect(dialog.queryByLabelText('Pontuação informada (opcional)')).toBeNull()
    const previa = within(dialog.getByRole('region', { name: 'Prévia do resultado' }))
    expect(previa.getByText(/Prévia: 0 de 2 itens respondidos/)).toBeTruthy()
    const registrar = dialog.getByRole('button', { name: 'Registrar avaliação' })
    expect(registrar).toHaveProperty('disabled', true)

    const banho = within(dialog.getByRole('group', { name: /Banho/ }))
    const vestir = within(dialog.getByRole('group', { name: /Vestir-se/ }))
    // Celular: um item por vez (o segundo começa escondido abaixo de `sm`).
    expect(dialog.getByRole('group', { name: /Vestir-se/ }).className).toMatch(/hidden sm:block/)
    await user.click(banho.getByLabelText(/Independente/))
    await user.click(dialog.getByRole('button', { name: /Próxima/ }))
    expect(dialog.getByRole('group', { name: /Banho/ }).className).toMatch(/hidden sm:block/)
    await user.click(vestir.getByLabelText(/Independente/))
    expect(previa.getByText('Prévia: 2 pontos · Independente')).toBeTruthy()
    expect(previa.getByText(/calculado pelo sistema ao registrar/)).toBeTruthy()

    await user.click(registrar)
    expect(mockPost).toHaveBeenCalledWith('/avaliacoes/', {
      residente_id: 'r1', instrumento_codigo: 'katz', respostas: { banho: 'independente', vestir: 'independente' },
    })
    const enviado = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(enviado).not.toHaveProperty('pontuacao')
    expect(enviado).not.toHaveProperty('classificacao')
  })

  it('E2.5: sem avaliacoes:aplicar_katz (Fisio, Nutri) a Katz não aparece em Nova avaliação', async () => {
    const user = userEvent.setup()
    renderEm('/avaliacoes', TUDO.filter(p => p !== 'avaliacoes:aplicar_katz'))
    await user.click(await screen.findByRole('button', { name: /Nova avaliação/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Antônia Ribeiro' })
    expect(dialog.queryByRole('option', { name: KATZ.nome })).toBeNull()
  })

  it('422 do servidor aparece com a mensagem dele', async () => {
    const user = userEvent.setup()
    mockPost.mockRejectedValueOnce({ response: { status: 422, data: { detail: {
      code: 'AVALIACAO_RESPOSTAS_INVALIDAS', message: 'Opção inválida no item Banho.', item: 'banho' } } } })
    renderEm('/avaliacoes?residente=r1&novo=1&tipo=Funcional&instrumento=Katz')
    const dialog = within(await screen.findByRole('dialog'))
    // Pedido da admissão que casa com uma escala do catálogo abre o formulário dela.
    expect(dialog.getByLabelText('Escala')).toHaveValue('katz')
    await waitFor(() => expect(dialog.getByLabelText('Residente')).toHaveValue('r1'))
    await user.click(within(dialog.getByRole('group', { name: /Banho/ })).getByLabelText(/Dependente/))
    await user.click(within(dialog.getByRole('group', { name: /Vestir-se/ })).getByLabelText(/Dependente/))
    await user.click(dialog.getByRole('button', { name: 'Registrar avaliação' }))
    expect(await dialog.findByText('Opção inválida no item Banho.')).toBeTruthy()
  })

  it('sem o catálogo, o registro livre continua possível', async () => {
    responde({ escalas: new Error('rede') })
    const user = userEvent.setup()
    renderEm()
    await user.click(await screen.findByRole('button', { name: /Nova avaliação/ }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.queryByLabelText('Escala')).toBeNull()
    expect(dialog.getByLabelText('Tipo')).toBeTruthy()
  })

  it('estorno de avaliação calculada: versão correta pelo mesmo formulário, só respostas', async () => {
    const user = userEvent.setup()
    responde({ avaliacoes: [CALCULADA] })
    mockPost.mockResolvedValue({ data: { estornado: {}, substituto: {} } } as any)
    renderEm('/avaliacoes', [...TUDO, 'avaliacoes:corrigir'])
    await user.click(await cartao('Funcional · Katz'))
    const dialogo = within(await screen.findByRole('dialog'))
    await user.click(dialogo.getByRole('button', { name: 'Estornar avaliação' }))
    await user.type(dialogo.getByLabelText('Motivo do estorno'), 'Vestir marcado errado')
    await user.click(dialogo.getByRole('checkbox', { name: /Registrar também a avaliação correta/ }))
    const vestir = within(dialogo.getByRole('group', { name: /Vestir-se/ }))
    expect(vestir.getByLabelText(/Dependente/)).toBeChecked()
    expect(dialogo.queryByLabelText('Pontuação')).toBeNull()
    await user.click(vestir.getByLabelText(/Independente/))
    await user.click(dialogo.getByRole('button', { name: 'Estornar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/avaliacoes/c1/estornar', {
      motivo: 'Vestir marcado errado',
      substituto: { instrumento_codigo: 'katz', respostas: { banho: 'independente', vestir: 'independente' } },
    }))
  })

  it('prévia e correspondência de escala (funções puras)', () => {
    expect(previaEscala(KATZ, { banho: 'independente' })).toEqual({ respondidos: 1, total: 2, pontuacao: null, classificacao: null })
    expect(previaEscala(KATZ, { banho: 'dependente', vestir: 'independente' }))
      .toEqual({ respondidos: 2, total: 2, pontuacao: 1, classificacao: 'Dependência importante' })
    expect(escalaCorrespondente(ESCALAS, { instrumento: 'KATZ' })?.codigo).toBe('katz')
    expect(escalaCorrespondente(ESCALAS, { tipo: 'Índice de Katz (avd)' })?.codigo).toBe('katz')
    expect(escalaCorrespondente(ESCALAS, { tipo: 'Nutricional', instrumento: 'MAN' })).toBeNull()
    expect(escalaCorrespondente(ESCALAS, { instrumento_codigo: 'morse', instrumento: 'Katz' })).toBeNull()
  })
})

describe('E5.4 (P27) — instrumentos das especialidades sem cálculo e observação cognitiva', () => {
  async function abrir(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole('button', { name: /Nova avaliação/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await dialog.findByRole('option', { name: 'Antônia Ribeiro' })
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r1')
    return dialog
  }

  it('TUG entra pelo nome, com pontuação e classificação como aplicadas; o sistema não calcula', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: avaliacao({ id: 'a9', residente_id: 'r1' }) } as any)
    renderEm()
    const dialog = await abrir(user)
    for (const nome of ['TUG (Timed Up and Go)', 'Escala de Equilíbrio de Berg', 'MAN (Miniavaliação Nutricional)', 'GDS-15 (Escala de Depressão Geriátrica)']) {
      expect(dialog.getByRole('option', { name: nome })).toBeTruthy()
    }
    await user.selectOptions(dialog.getByLabelText('Escala'), 'sem-calculo:tug')
    expect(dialog.getByText(/não calcula este instrumento/)).toBeTruthy()
    expect(dialog.queryByLabelText('Tipo')).toBeNull()
    await user.type(dialog.getByLabelText('Pontuação informada (opcional)'), '24')
    await user.click(dialog.getByRole('button', { name: 'Registrar avaliação' }))
    expect(mockPost).toHaveBeenCalledWith('/avaliacoes/', {
      residente_id: 'r1', tipo: 'TUG (Timed Up and Go)', instrumento: 'TUG (Timed Up and Go)', pontuacao: 24,
    })
    // Nada de código de catálogo: o valor fica marcado como informado pelo backend.
    expect(mockPost.mock.calls[0][1]).not.toHaveProperty('instrumento_codigo')
  })

  it('observação cognitiva: atenção, memória, orientação e fala em texto, sem escore', async () => {
    const user = userEvent.setup()
    mockPost.mockResolvedValueOnce({ data: avaliacao({ id: 'a10', residente_id: 'r1' }) } as any)
    renderEm()
    const dialog = await abrir(user)
    await user.selectOptions(dialog.getByLabelText('Escala'), 'observacao-cognitiva')
    expect(dialog.queryByLabelText('Pontuação informada (opcional)')).toBeNull()
    expect((dialog.getByRole('button', { name: 'Registrar avaliação' }) as HTMLButtonElement).disabled).toBe(true)
    await user.type(dialog.getByLabelText('Memória (opcional)'), 'Esquece recados do dia')
    await user.type(dialog.getByLabelText('Orientação (opcional)'), ' Orientada no tempo ')
    await user.click(dialog.getByRole('button', { name: 'Registrar avaliação' }))
    expect(mockPost).toHaveBeenCalledWith('/avaliacoes/', {
      residente_id: 'r1', tipo: 'Observação cognitiva',
      respostas: { 'Memória': 'Esquece recados do dia', 'Orientação': 'Orientada no tempo' },
    })
  })
})

