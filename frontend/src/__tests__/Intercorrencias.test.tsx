import { describe, it, expect, vi, beforeEach } from 'vitest'
import { deCampoDataHora } from '../lib/tempo'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router'
import { Intercorrencias } from '../pages/Intercorrencias'
import { ResidenteProntuario } from '../pages/ResidenteProntuario'
import { api } from '../services/api'
import * as servico from '../services/intercorrencias'

// Preserva os helpers reais (mensagemDeErro, formatDateTime); só o cliente HTTP é mockado.
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const mockPut = vi.mocked(api.put)
const mockPatch = vi.mocked(api.patch)
const mockDelete = vi.mocked(api.delete)

const RESIDENTES = [
  { id: 'res-1', nome: 'Maria Silva' },
  { id: 'res-2', nome: 'João Souza' },
]

const REGISTRO = {
  id: 'int-1',
  residente_id: 'res-1',
  tipo: 'Queda no banheiro',
  categoria: 'queda',
  gravidade: 'moderada' as const,
  situacao: 'aberta' as const,
  ocorrido_em: '2026-09-16T03:00:00Z',
  data: '2026-09-16T07:20:00Z',
  responsavel: 'Enf. Ana Lima',
  sbar_situacao: 'Encontrada sentada no chão',
  providencia: 'Avaliada, sem lesão aparente',
  desfecho: null,
}

interface Opcoes {
  registros?: unknown[]
  erroLista?: unknown
  residentes?: unknown[]
  erroResidentes?: unknown
  listaPendente?: boolean
}

function respondeCom(opcoes: Opcoes = {}) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/intercorrencias/') {
      if (opcoes.listaPendente) return new Promise(() => {}) as any
      if (opcoes.erroLista) return Promise.reject(opcoes.erroLista)
      return Promise.resolve({ data: opcoes.registros ?? [] } as any)
    }
    if (url === '/residentes/') {
      if (opcoes.erroResidentes) return Promise.reject(opcoes.erroResidentes)
      return Promise.resolve({ data: opcoes.residentes ?? RESIDENTES } as any)
    }
    throw new Error(`URL inesperada em Intercorrencias: ${url}`)
  })
}

function renderPagina(rota = '/intercorrencias') {
  return render(<MemoryRouter initialEntries={[rota]}><Intercorrencias /></MemoryRouter>)
}

const urlsChamadas = () => mockGet.mock.calls.map(c => c[0])
const chamadasDaLista = () => mockGet.mock.calls.filter(c => c[0] === '/intercorrencias/')

async function abrirModal(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: '+ Registrar intercorrência' }))
  return screen.getByRole('dialog', { name: 'Registrar intercorrência' })
}

const erroHttp = (status: number, detail: unknown) => ({ response: { status, data: { detail } } })

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
})

describe('Intercorrências — estados de tela', () => {
  it('1. LOADING aparece antes da resposta', async () => {
    respondeCom({ listaPendente: true })
    renderPagina()
    expect(await screen.findByText('Carregando intercorrências…')).toBeTruthy()
    expect(screen.queryByText('Nenhuma intercorrência registrada')).toBeNull()
  })

  it('2. EMPTY legítimo mostra estado vazio, sem alerta de erro', async () => {
    respondeCom({ registros: [] })
    renderPagina()
    expect(await screen.findByText('Nenhuma intercorrência registrada')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('3. ERROR exibe alerta e oferece nova tentativa', async () => {
    respondeCom({ erroLista: new Error('offline') })
    renderPagina()
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Tentar novamente' })).toBeTruthy()
    expect(screen.queryByText('Nenhuma intercorrência registrada')).toBeNull()
  })

  it('4. 403 na leitura nunca vira lista vazia', async () => {
    respondeCom({ erroLista: erroHttp(403, { code: 'PERMISSION_DENIED', message: 'Permissão não autorizada' }) })
    renderPagina()
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByText('Permissão não autorizada')).toBeTruthy()
    expect(screen.queryByText('Nenhuma intercorrência registrada')).toBeNull()
  })

  it('5. SUCCESS lista com tipo, gravidade, situação, hora do evento e autoria', async () => {
    respondeCom({ registros: [REGISTRO] })
    renderPagina()
    const cartao = await screen.findByRole('article')
    expect(within(cartao).getByText('Maria Silva')).toBeTruthy()
    expect(within(cartao).getByText('Queda no banheiro')).toBeTruthy()
    expect(within(cartao).getByText('Moderada')).toBeTruthy()
    expect(within(cartao).getByText('Aberta')).toBeTruthy()
    expect(within(cartao).getByText('Registrado por Enf. Ana Lima')).toBeTruthy()
    expect(within(cartao).getByText(/Encontrada sentada no chão/)).toBeTruthy()
    expect(within(cartao).getByText(/Avaliada, sem lesão aparente/)).toBeTruthy()
  })
})

describe('Intercorrências — destino dos alertas (M5)', () => {
  it('?residente= filtra a consulta e ?id= destaca o registro', async () => {
    respondeCom({ registros: [REGISTRO, { ...REGISTRO, id: 'int-2', tipo: 'Febre' }] })
    renderPagina('/intercorrencias?residente=res-1&id=int-2')
    await screen.findByText('Febre')
    expect(chamadasDaLista()[0][1]).toEqual({ params: { residente_id: 'res-1' } })
    expect((screen.getByLabelText('Residente') as HTMLSelectElement).value).toBe('res-1')
    expect(screen.getByText('Febre').closest('article')?.getAttribute('aria-current')).toBe('true')
    expect(screen.getByText('Queda no banheiro').closest('article')?.getAttribute('aria-current')).toBeNull()
  })
})

describe('Intercorrências — contrato da API', () => {
  it('6. consulta GET /intercorrencias/ e a lista de residentes', async () => {
    respondeCom({ registros: [REGISTRO] })
    renderPagina()
    await screen.findByRole('article')
    expect(urlsChamadas()).toContain('/intercorrencias/')
    expect(urlsChamadas()).toContain('/residentes/')
  })

  it('7. filtrar por residente envia residente_id e oferece o prontuário', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [REGISTRO] })
    renderPagina()
    await screen.findByRole('article')

    await user.selectOptions(screen.getByLabelText('Residente'), 'res-2')

    await waitFor(() => {
      expect(chamadasDaLista().some(c => (c[1] as any)?.params?.residente_id === 'res-2')).toBe(true)
    })
    expect(screen.getByRole('link', { name: 'Abrir prontuário' }).getAttribute('href')).toBe('/residentes/res-2')
  })

  it('8. criação válida envia POST com apenas os campos do contrato', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Engasgo')
    await user.selectOptions(within(dialog).getByLabelText('Gravidade'), 'grave')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const [url, payload] = mockPost.mock.calls[0] as [string, Record<string, unknown>]
    expect(url).toBe('/intercorrencias/')
    expect(payload.residente_id).toBe('res-1')
    expect(payload.tipo).toBe('Engasgo')
    expect(payload.categoria).toBe('queda')
    expect(payload.gravidade).toBe('grave')
    // Campos do backend jamais viajam do cliente.
    for (const proibido of ['ilpi_id', 'responsavel', 'situacao', 'desfecho', 'data']) {
      expect(payload).not.toHaveProperty(proibido)
    }
    // SBAR e providência são opcionais: em branco, não são enviados.
    for (const opcional of ['sbar_situacao', 'sbar_contexto', 'sbar_avaliacao', 'sbar_recomendacao', 'providencia']) {
      expect(payload).not.toHaveProperty(opcional)
    }
  })

  it('9. SBAR e providência preenchidos viajam no payload', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.type(within(dialog).getByLabelText('Situação'), 'Encontrada no chão')
    await user.type(within(dialog).getByLabelText('Providência'), 'Sinais vitais aferidos')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const payload = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(payload.sbar_situacao).toBe('Encontrada no chão')
    expect(payload.providencia).toBe('Sinais vitais aferidos')
    expect(payload).not.toHaveProperty('sbar_contexto')
  })

  it('10. sucesso recarrega a listagem e confirma sem alert() nativo', async () => {
    const user = userEvent.setup()
    const alertSpy = vi.spyOn(window, 'alert').mockImplementation(() => {})
    respondeCom({ registros: [] })
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    expect(await screen.findByText('Intercorrência registrada.')).toBeTruthy()
    await waitFor(() => expect(chamadasDaLista().length).toBeGreaterThanOrEqual(2))
    expect(alertSpy).not.toHaveBeenCalled()
    alertSpy.mockRestore()
  })

  it('11. a tela nunca usa PATCH, PUT ou DELETE', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [REGISTRO] })
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPatch).not.toHaveBeenCalled()
    expect(mockPut).not.toHaveBeenCalled()
    expect(mockDelete).not.toHaveBeenCalled()
    // Sem edição: correção é o estorno. Pós-QA E5.7: encerrar passou a ser desta tela (POST /encerrar, testado abaixo).
    expect(screen.queryByRole('button', { name: /corrigir|editar|excluir/i })).toBeNull()
    expect(Object.keys(servico).some(k => /encerrar|corrigir|atualizar|excluir/i.test(k))).toBe(false)
  })
})

describe('Intercorrências — ocorrido_em', () => {
  it('12. vem preenchido com o momento atual', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    renderPagina()

    const dialog = await abrirModal(user)
    const campo = within(dialog).getByLabelText('Data e hora da ocorrência') as HTMLInputElement
    expect(campo.value).toBeTruthy()
    // E1.1 (#371): o campo é hora local da ILPI (America/Sao_Paulo, UTC-3), não do aparelho.
    const diferenca = Math.abs(deCampoDataHora(campo.value)!.getTime() - Date.now())
    expect(diferenca).toBeLessThan(120_000)
  })

  it('13. impede escolher futuro pelo atributo max e envia ISO com fuso', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderPagina()

    const dialog = await abrirModal(user)
    const campo = within(dialog).getByLabelText('Data e hora da ocorrência') as HTMLInputElement
    expect(campo.getAttribute('max')).toBeTruthy()
    expect(new Date(campo.getAttribute('max') as string).getTime()).toBeLessThanOrEqual(Date.now() + 60_000)

    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const payload = mockPost.mock.calls[0][1] as { ocorrido_em?: string }
    // toISOString sempre emite UTC com Z: timezone-aware, como o backend exige.
    expect(payload.ocorrido_em).toMatch(/Z$/)
    expect(Number.isNaN(new Date(payload.ocorrido_em as string).getTime())).toBe(false)
  })

  it('14. aceita hora retroativa e a converte a partir da hora local', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda noturna')
    fireEvent.change(within(dialog).getByLabelText('Data e hora da ocorrência'), {
      target: { value: '2026-09-10T03:20' },
    })
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const payload = mockPost.mock.calls[0][1] as { ocorrido_em?: string }
    // E1.1 (#371): o campo é hora local da ILPI (America/Sao_Paulo, UTC-3), não do aparelho.
    expect(payload.ocorrido_em).toBe('2026-09-10T06:20:00.000Z')
  })

  it('15. hora futura é recusada na tela, sem chamar a API', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    const daquiUmaHora = new Date(Date.now() + 3_600_000)
    fireEvent.change(within(dialog).getByLabelText('Data e hora da ocorrência'), {
      target: { value: servico.paraInputLocal(daquiUmaHora) },
    })
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('A ocorrência não pode estar no futuro.')
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('16. não existe edição posterior de ocorrido_em na listagem', async () => {
    respondeCom({ registros: [REGISTRO] })
    renderPagina()
    const cartao = await screen.findByRole('article')
    // #339: nenhuma ação edita campo. Pós-QA E5.7: a aberta também oferece encerrar (só acrescenta o desfecho).
    expect(within(cartao).getAllByRole('button').map(b => b.textContent)).toEqual(['Encerrar', 'Estornar'])
    expect(within(cartao).queryByRole('textbox')).toBeNull()
    expect(cartao.querySelector('input[type="datetime-local"]')).toBeNull()
  })
})

describe('Intercorrências — validações espelhadas', () => {
  it('17. tipo vazio não chama a API', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Informe a descrição curta da intercorrência.')
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('18. residente não selecionado na tela geral bloqueia o envio', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    renderPagina()

    const dialog = await abrirModal(user)
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Selecione o residente.')
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('19. gravidade oferece exatamente os valores aceitos pelo backend', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    renderPagina()

    const dialog = await abrirModal(user)
    const select = within(dialog).getByLabelText('Gravidade') as HTMLSelectElement
    expect([...select.options].map(o => o.value)).toEqual(['leve', 'moderada', 'grave'])
    // Sempre há um valor válido: o contrato exige gravidade e o campo nunca fica vazio.
    expect(select.value).toBe('leve')
  })

  it('20. tipo acima de 100 caracteres é recusado antes da API', async () => {
    respondeCom({ registros: [] })
    const { erro, payload } = servico.montarPayload('res-1', {
      ...servico.formularioVazio(),
      categoria: 'queda',
      tipo: 'x'.repeat(101),
    })
    expect(erro).toBe('A descrição curta deve ter no máximo 100 caracteres.')
    expect(payload).toBeNull()
  })
})

describe('Intercorrências — respostas de erro do backend', () => {
  it('21. 404 não revela se o residente existe em outro tenant', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockRejectedValueOnce(erroHttp(404, { code: 'RESOURCE_NOT_FOUND', message: 'Recurso nao encontrado' }))
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    const alerta = await within(dialog).findByRole('alert')
    expect(alerta).toHaveTextContent('Recurso nao encontrado')
    expect(alerta.textContent).not.toMatch(/institui|ILPI|outro tenant/i)
  })

  it('22. 422 do backend é exibido de forma compreensível', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockRejectedValueOnce(erroHttp(422, 'Ocorrido em nao pode estar no futuro'))
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Ocorrido em nao pode estar no futuro')
  })

  it('23. 409 do backend é exibido sem expor detalhe interno', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [] })
    mockPost.mockRejectedValueOnce(
      erroHttp(409, { code: 'INTERCORRENCIA_CONFLITO', message: 'Registro alterado; consulte novamente' }),
    )
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    const alerta = await within(dialog).findByRole('alert')
    expect(alerta).toHaveTextContent('Registro alterado; consulte novamente')
    // `code` é identificador técnico e não vai para a tela.
    expect(alerta.textContent).not.toMatch(/INTERCORRENCIA_CONFLITO/)
  })

  it('24. 403 na criação retira a ação e explica, mantendo a consulta', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [REGISTRO] })
    mockPost.mockRejectedValueOnce(erroHttp(403, { code: 'PERMISSION_DENIED', message: 'Permissão não autorizada' }))
    renderPagina()

    const dialog = await abrirModal(user)
    await user.selectOptions(within(dialog).getByLabelText('Residente'), 'res-1')
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await within(dialog).findByRole('alert')
    await user.click(within(dialog).getByRole('button', { name: 'Fechar' }))

    expect(await screen.findByText('Seu perfil não permite registrar intercorrências. A consulta continua disponível.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: '+ Registrar intercorrência' })).toBeNull()
    expect(within(screen.getByRole('article')).getByText('Maria Silva')).toBeTruthy()
  })

  it('25. falha ao listar residentes degrada para o identificador', async () => {
    respondeCom({ registros: [REGISTRO], erroResidentes: new Error('sem permissão') })
    renderPagina()
    expect(await screen.findByText('res-1')).toBeTruthy()
    expect(screen.getByText(/Não foi possível carregar a lista de residentes/)).toBeTruthy()
  })
})

describe('Intercorrências — registro legado', () => {
  // Antes da C.4 a gravidade podia ficar vazia ou em texto livre; a API devolve
  // como gravado (IntercorrenciaResponse). A tela não pode inventar uma gravidade.
  const CORES_GRAVIDADE = ['badge-success', 'badge-warning', 'badge-danger']

  it('31. gravidade nula aparece como não informada, sem cor de gravidade', async () => {
    respondeCom({ registros: [{ ...REGISTRO, gravidade: null }] })
    renderPagina()
    const cartao = await screen.findByRole('article')
    const selo = within(cartao).getByText('Gravidade não informada')
    for (const cor of CORES_GRAVIDADE) expect(selo.className).not.toContain(cor)
    expect(within(cartao).queryByText(/^(Leve|Moderada|Grave)$/)).toBeNull()
    // O restante do cartão continua legível.
    expect(within(cartao).getByText('Queda no banheiro')).toBeTruthy()
    expect(within(cartao).getByText('Aberta')).toBeTruthy()
  })

  it('32. texto legado fora do conjunto aparece como gravado, em selo neutro', async () => {
    respondeCom({ registros: [{ ...REGISTRO, gravidade: 'Alta' }] })
    renderPagina()
    const cartao = await screen.findByRole('article')
    const selo = within(cartao).getByText('Alta')
    for (const cor of CORES_GRAVIDADE) expect(selo.className).not.toContain(cor)
  })

  it('33. registro legado convive com os atuais na mesma listagem', async () => {
    respondeCom({ registros: [REGISTRO, { ...REGISTRO, id: 'int-legado', gravidade: null }] })
    renderPagina()
    const cartoes = await screen.findAllByRole('article')
    expect(cartoes).toHaveLength(2)
    expect(within(cartoes[0]).getByText('Moderada').className).toContain('badge-warning')
    expect(within(cartoes[1]).getByText('Gravidade não informada')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('Intercorrências — situação e tipo legados (#110)', () => {
  // Antes da C.4 a situação podia ser "Aberta", nula ou texto livre, e o tipo
  // vazio. A API devolve como gravado; só `aberta`/`encerrada` têm efeito.
  const LEGADOS = [
    { ...REGISTRO, id: 'leg-maiuscula', situacao: 'Aberta' },
    { ...REGISTRO, id: 'leg-nula', situacao: null },
    { ...REGISTRO, id: 'leg-texto', situacao: 'Encerrada' },
  ]

  it('34. situação fora do contrato aparece como gravada, nunca como "Encerrada"', async () => {
    respondeCom({ registros: LEGADOS })
    renderPagina()
    const cartoes = await screen.findAllByRole('article')
    expect(cartoes).toHaveLength(3)
    const esperados = ['Aberta', 'Situação não informada', 'Encerrada']
    cartoes.forEach((cartao, i) => {
      const selo = within(cartao).getByText(esperados[i])
      expect(selo.className).not.toContain('badge-success')
      expect(selo.className).not.toContain('badge-warning')
      expect(within(cartao).getByText(/não entra no plantão nem nos alertas/)).toBeTruthy()
      expect(cartao.className).not.toContain('border-l-success')
    })
    // Nenhuma conta como aberta: o aviso de abertas não aparece.
    expect(screen.queryByText(/intercorrências? abertas?/)).toBeNull()
  })

  it('35. registro legado não entra na contagem de abertas ao lado de um atual', async () => {
    respondeCom({ registros: [REGISTRO, LEGADOS[0]] })
    renderPagina()
    await screen.findAllByRole('article')
    expect(await screen.findByText(/1 intercorrência aberta/)).toBeTruthy()
  })

  it('36. tipo vazio aparece como "Tipo não informado"', async () => {
    respondeCom({ registros: [{ ...REGISTRO, tipo: '   ' }] })
    renderPagina()
    const cartao = await screen.findByRole('article')
    expect(within(cartao).getByText('Tipo não informado')).toBeTruthy()
    // Registro atual com tipo vazio continua aberto normalmente.
    expect(within(cartao).getByText('Aberta').className).toContain('badge-warning')
  })
})

describe('Intercorrências — layout responsivo', () => {
  it('26. listagem escala de uma para três colunas', async () => {
    respondeCom({ registros: [REGISTRO] })
    renderPagina()
    const cartao = await screen.findByRole('article')
    expect(cartao.parentElement?.className).toContain('md:grid-cols-2')
    expect(cartao.parentElement?.className).toContain('xl:grid-cols-3')
  })
})

describe('Prontuário — registro no contexto do residente', () => {
  const RESIDENTE = { id: 'r1', nome: 'Maria da Silva', situacao: 'Ativo', data_nascimento: '1940-05-10', sexo: 'F' }
  const PRONTUARIO_VAZIO = { items: [], next_cursor: null, has_more: false }

  function respondeProntuario() {
    mockGet.mockImplementation((url: string) => {
      if (url === '/residentes/r1') return Promise.resolve({ data: RESIDENTE } as any)
      if (url === '/residentes/r1/prontuario') return Promise.resolve({ data: PRONTUARIO_VAZIO } as any)
      throw new Error(`URL inesperada no prontuário: ${url}`)
    })
  }

  function renderProntuario() {
    return render(
      <MemoryRouter initialEntries={['/residentes/r1']}>
        <Routes>
          <Route path="/residentes/:id" element={<ResidenteProntuario />} />
        </Routes>
      </MemoryRouter>,
    )
  }

  /** UX-NAV-3: o registro na ficha é um menu "+ Registrar" com o residente fixo. */
  async function abrirRegistro(user: ReturnType<typeof userEvent.setup>, opcao: 'Sinais vitais' | 'Intercorrência') {
    await user.click(await screen.findByRole('button', { name: '+ Registrar' }))
    await user.click(await screen.findByRole('menuitem', { name: opcao }))
  }

  it('27. UX-NAV-3: uma ação primária "Registrar" reúne as duas opções e empilha no celular', async () => {
    const user = userEvent.setup()
    respondeProntuario()
    renderProntuario()

    const registrar = await screen.findByRole('button', { name: '+ Registrar' })
    expect(registrar.className).toContain('btn-primary')
    expect(registrar.parentElement?.className).toContain('flex-col')
    expect(registrar.parentElement?.className).toContain('sm:flex-row')
    await user.click(registrar)
    expect((await screen.findAllByRole('menuitem')).map(i => i.textContent)).toEqual(['Sinais vitais', 'Intercorrência'])
  })

  it('28. registra com o residente da rota, sem deixar trocá-lo', async () => {
    const user = userEvent.setup()
    respondeProntuario()
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderProntuario()

    await abrirRegistro(user, 'Intercorrência')
    const dialog = screen.getByRole('dialog', { name: 'Registrar intercorrência' })

    expect(within(dialog).getByText('Maria da Silva')).toBeTruthy()
    expect(within(dialog).queryByLabelText('Residente')).toBeNull()

    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/intercorrencias/')
    expect(mockPost.mock.calls[0][1]).toMatchObject({ residente_id: 'r1', tipo: 'Queda', categoria: 'queda', gravidade: 'leve' })
  })

  it('29. sucesso recarrega o prontuário para refletir a origem intercorrencia', async () => {
    const user = userEvent.setup()
    respondeProntuario()
    mockPost.mockResolvedValueOnce({ data: { id: 'int-novo' } } as any)
    renderProntuario()

    await abrirRegistro(user, 'Intercorrência')
    const dialog = screen.getByRole('dialog', { name: 'Registrar intercorrência' })
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    expect(await screen.findByText('Intercorrência registrada.')).toBeTruthy()
    await waitFor(() =>
      expect(urlsChamadas().filter(u => u === '/residentes/r1/prontuario').length).toBeGreaterThanOrEqual(2),
    )
  })

  it('30. 403 retira apenas a ação de intercorrência, preservando sinais vitais', async () => {
    const user = userEvent.setup()
    respondeProntuario()
    mockPost.mockRejectedValueOnce(erroHttp(403, { code: 'PERMISSION_DENIED', message: 'Permissão não autorizada' }))
    renderProntuario()

    await abrirRegistro(user, 'Intercorrência')
    const dialog = screen.getByRole('dialog', { name: 'Registrar intercorrência' })
    await user.click(within(dialog).getByRole('radio', { name: 'Queda' }))
    await user.type(within(dialog).getByLabelText('Descrição curta'), 'Queda')
    await user.click(within(dialog).getByRole('button', { name: 'Registrar' }))

    await within(dialog).findByRole('alert')
    await user.click(within(dialog).getByRole('button', { name: 'Fechar' }))

    expect(await screen.findByText('Seu perfil não permite registrar intercorrências. A consulta continua disponível.')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: '+ Registrar' }))
    expect(screen.queryByRole('menuitem', { name: 'Intercorrência' })).toBeNull()
    // A capacidade de sinais vitais é independente e continua oferecida.
    expect(screen.getByRole('menuitem', { name: 'Sinais vitais' })).toBeTruthy()
  })
})

describe('Intercorrências — estorno (#339)', () => {
  it('37. estornar envia só o motivo, recarrega e mostra a marca no lugar da ação', async () => {
    const user = userEvent.setup()
    const estornado = { ...REGISTRO, estornado_em: '2026-09-16T09:00:00Z', estornado_por: 'u-1', motivo_estorno: 'Residente errado' }
    let lista: unknown[] = [REGISTRO]
    mockGet.mockImplementation((url: string) => {
      if (url === '/intercorrencias/') return Promise.resolve({ data: lista } as any)
      if (url === '/residentes/') return Promise.resolve({ data: RESIDENTES } as any)
      throw new Error(`URL inesperada: ${url}`)
    })
    mockPost.mockImplementation(async () => { lista = [estornado]; return { data: { estornado, substituto: null } } as any })
    renderPagina()

    await user.click(await screen.findByRole('button', { name: 'Estornar' }))
    const motivo = screen.getByLabelText('Motivo do estorno')
    await user.type(motivo, '  Residente errado ')
    await user.click(screen.getByRole('button', { name: /Estornar/ }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/intercorrencias/int-1/estornar', { motivo: 'Residente errado' }))
    expect(await screen.findByText(/Motivo: Residente errado/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Estornar' })).not.toBeInTheDocument()
    // Estornada não conta como aberta.
    expect(screen.queryByText(/intercorrência aberta/)).not.toBeInTheDocument()
    expect(mockPatch).not.toHaveBeenCalled()
  })

  it('38. motivo vazio não chama a API', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [REGISTRO] })
    renderPagina()
    await user.click(await screen.findByRole('button', { name: 'Estornar' }))
    const form = screen.getByLabelText('Motivo do estorno').closest('form')!
    expect(within(form).getByRole('button', { name: /Estornar/ })).toBeDisabled()
    fireEvent.submit(form)
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('39. versão correta preenchida vai no mesmo pedido, sem residente nem hora', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [REGISTRO] })
    mockPost.mockResolvedValue({ data: { estornado: REGISTRO, substituto: REGISTRO } } as any)
    renderPagina()
    await user.click(await screen.findByRole('button', { name: 'Estornar' }))
    await user.type(screen.getByLabelText('Motivo do estorno'), 'Gravidade errada')
    await user.click(screen.getByRole('checkbox', { name: /Registrar também a intercorrência correta/ }))
    expect(screen.getByLabelText('Descrição curta')).toHaveValue('Queda no banheiro')
    // #438: o substituto herda a categoria do original.
    expect(screen.getByRole('radio', { name: 'Queda' })).toBeChecked()
    expect(screen.getByLabelText('Providência')).toHaveValue('Avaliada, sem lesão aparente')
    await user.selectOptions(screen.getByLabelText('Gravidade'), 'grave')
    await user.click(screen.getByRole('button', { name: /^Estornar$/ }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/intercorrencias/int-1/estornar', {
      motivo: 'Gravidade errada',
      substituto: {
        tipo: 'Queda no banheiro', categoria: 'queda', gravidade: 'grave',
        sbar_situacao: 'Encontrada sentada no chão', providencia: 'Avaliada, sem lesão aparente',
      },
    }))
    expect(await screen.findByText('Intercorrência estornada e versão correta registrada.')).toBeInTheDocument()
  })

  it('40. gravidade legada vazia precisa ser escolhida antes de enviar', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [{ ...REGISTRO, gravidade: null }] })
    renderPagina()
    await user.click(await screen.findByRole('button', { name: 'Estornar' }))
    await user.type(screen.getByLabelText('Motivo do estorno'), 'x')
    await user.click(screen.getByRole('checkbox', { name: /Registrar também/ }))
    expect(screen.getByLabelText('Gravidade')).toHaveValue('')
    await user.click(screen.getByRole('button', { name: /^Estornar$/ }))
    expect(await screen.findByText('Informe a gravidade.')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })
})

describe('Pós-QA E5.7 — abrir, acompanhar e encerrar na mesma tela', () => {
  it('encerra a intercorrência aberta com o desfecho, sem ir ao Meu Plantão', async () => {
    const user = userEvent.setup()
    respondeCom({ registros: [REGISTRO] })
    mockPost.mockResolvedValueOnce({ data: { ...REGISTRO, situacao: 'encerrada', desfecho: 'Sem lesão' } } as any)
    renderPagina()
    expect(await screen.findByText(/encerre aqui mesmo/)).toBeTruthy()
    expect(screen.getByText(/aberta há/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Encerrar' }))
    await user.click(screen.getByRole('button', { name: 'Confirmar encerramento' }))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Informe o desfecho da intercorrência.')
    expect(mockPost).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText('Desfecho'), 'Sem lesão')
    await user.click(screen.getByRole('button', { name: 'Confirmar encerramento' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/intercorrencias/int-1/encerrar', { desfecho: 'Sem lesão' }))
    expect(await screen.findByText('Intercorrência encerrada.')).toBeTruthy()
    expect(mockPatch).not.toHaveBeenCalled()
  })

  it('encerrada ou estornada não oferece Encerrar', async () => {
    respondeCom({ registros: [
      { ...REGISTRO, id: 'int-2', situacao: 'encerrada', desfecho: 'Resolvido' },
      { ...REGISTRO, id: 'int-3', estornado_em: '2026-09-16T08:00:00Z', motivo_estorno: 'Duplicada' },
    ] })
    renderPagina()
    expect(await screen.findByText(/Resolvido/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Encerrar' })).toBeNull()
  })
})
