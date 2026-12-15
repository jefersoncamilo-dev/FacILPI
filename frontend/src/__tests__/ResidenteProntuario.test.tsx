import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router'
import { Residentes } from '../pages/Residentes'
import { ResidenteProntuario } from '../pages/ResidenteProntuario'
import { api } from '../services/api'
import type { ProntuarioResponse } from '../services/prontuario'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  }
})

const mockGet = vi.mocked(api.get)

const RESIDENTE = { id: 'r1', nome: 'Maria da Silva', situacao: 'Ativo', data_nascimento: '1940-05-10', sexo: 'F' }

function evento(overrides: Partial<ProntuarioResponse['items'][number]> = {}) {
  return {
    origem: 'avaliacao' as const,
    categoria: 'clinico' as const,
    tipo: 'avaliacao',
    registro_id: 'ev1',
    residente_id: 'r1',
    ocorrido_em: new Date().toISOString(),
    registrado_em: new Date().toISOString(),
    autor_id: null,
    autor_nome: 'Enf. Ana Lima',
    resumo: 'Avaliação funcional',
    situacao: null,
    estornado: false,
    substituido: false,
    substituido_por: null,
    substituto: false,
    substitui_id: null,
    motivo_estorno: null,
    link: null,
    ...overrides,
  }
}

function renderTela(idInicial = 'r1') {
  return render(
    <MemoryRouter initialEntries={[`/residentes/${idInicial}?aba=linha-do-tempo`]}>
      <Routes>
        <Route path="/residentes" element={<Residentes />} />
        <Route path="/residentes/:id" element={<ResidenteProntuario />} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('ResidenteProntuario', () => {
  it('1. renderiza eventos recebidos e agrupa por data', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [evento()], next_cursor: null, has_more: false } } as any)
    renderTela()
    expect(await screen.findByText('Avaliação funcional')).toBeTruthy()
    // "Hoje" também é o nome de uma aba (UX-NAV-3); aqui é o título do grupo de datas.
    expect(screen.getByRole('heading', { name: 'Hoje' })).toBeTruthy()
    expect(screen.getByText('Maria da Silva')).toBeTruthy()
  })

  it('2. estado vazio quando items=[]', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    renderTela()
    expect(await screen.findByText('Nenhum evento encontrado')).toBeTruthy()
  })

  it('3. estado de loading aparece antes da resposta', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    let resolver: (v: any) => void = () => {}
    mockGet.mockImplementationOnce(() => new Promise(r => { resolver = r }))
    renderTela()
    expect(await screen.findByText('Carregando prontuário…')).toBeTruthy()
    resolver({ data: { items: [], next_cursor: null, has_more: false } })
    await waitFor(() => expect(screen.queryByText('Carregando prontuário…')).toBeNull())
  })

  it('4. 403 integral (sem eventos prévios) mostra a negativa única, sem "Tentar novamente" (E3.3)', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockRejectedValueOnce({ response: { status: 403 } })
    renderTela()
    expect(await screen.findByText('Seu perfil não acessa estes registros do prontuário. Fale com a coordenação.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Tentar novamente' })).toBeNull()
  })

  it('5. 404 do residente mostra mensagem genérica, sem revelar cross-tenant', async () => {
    mockGet.mockRejectedValueOnce({ response: { status: 404 } })
    renderTela()
    expect(await screen.findByText('Residente não encontrado.')).toBeTruthy()
  })

  it('6. 422 de filtro é distinto de 403/404', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockRejectedValueOnce({ response: { status: 422 } })
    renderTela()
    expect(await screen.findByText('Os filtros informados são inválidos.')).toBeTruthy()
  })

  it('7. resposta parcial (algumas origens) renderiza normalmente, sem aviso de dados omitidos', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [evento()], next_cursor: null, has_more: false } } as any)
    renderTela()
    expect(await screen.findByText('Avaliação funcional')).toBeTruthy()
    expect(screen.queryByText(/omitid/i)).toBeNull()
    expect(screen.queryByText(/faltam/i)).toBeNull()
  })

  it('8. 403 ao trocar filtro preserva eventos já carregados e mostra erro associado ao filtro', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [evento()], next_cursor: null, has_more: false } } as any)
    renderTela()
    expect(await screen.findByText('Avaliação funcional')).toBeTruthy()

    mockGet.mockRejectedValueOnce({ response: { status: 403 } })
    const selects = screen.getAllByRole('combobox')
    await user.selectOptions(selects[0], 'medicacao')

    expect(await screen.findByText('Você não tem permissão para ver estes registros.')).toBeTruthy()
    // evento anterior continua visível — não foi substituído por erro de tela inteira
    expect(screen.getByText('Avaliação funcional')).toBeTruthy()
  })

  it('9. paginação: carregar mais anexa itens usando next_cursor/has_more', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ registro_id: 'ev1' })], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    expect(await screen.findByText('Avaliação funcional')).toBeTruthy()
    const botao = screen.getByRole('button', { name: 'Carregar mais' })

    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ registro_id: 'ev2', resumo: 'Segunda avaliação' })], next_cursor: null, has_more: false },
    } as any)
    await user.click(botao)
    expect(await screen.findByText('Segunda avaliação')).toBeTruthy()
    expect(screen.getByText('Avaliação funcional')).toBeTruthy()
    expect(mockGet).toHaveBeenLastCalledWith('/residentes/r1/prontuario', expect.objectContaining({ params: expect.objectContaining({ cursor: 'cursor-1' }) }))
  })

  it('10. falha ao carregar página adicional preserva os eventos já carregados', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento()], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    expect(await screen.findByText('Avaliação funcional')).toBeTruthy()

    mockGet.mockRejectedValueOnce({ response: { status: 500 } })
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }))

    expect(await screen.findByText('Não foi possível carregar o prontuário agora.')).toBeTruthy()
    expect(screen.getByText('Avaliação funcional')).toBeTruthy()
  })

  it('11. evento estornado mostra texto explícito, não só cor', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ estornado: true, motivo_estorno: 'Registro duplicado' })], next_cursor: null, has_more: false },
    } as any)
    renderTela()
    expect(await screen.findByText('Estornado')).toBeTruthy()
    expect(screen.getByText('Motivo: Registro duplicado')).toBeTruthy()
  })

  it('12. evento substituído mostra texto explícito', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ substituido: true })], next_cursor: null, has_more: false },
    } as any)
    renderTela()
    expect(await screen.findByText('Substituído')).toBeTruthy()
  })

  it('13. autor exibido pelo nome resolvido no servidor', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ autor_id: null, autor_nome: 'Enf. Ana Lima' })], next_cursor: null, has_more: false },
    } as any)
    renderTela()
    expect(await screen.findByText('Enf. Ana Lima')).toBeTruthy()
  })

  it('14. UUID do autor nunca aparece na tela, nem truncado', async () => {
    const uuid = 'f3a9c1d2-1234-4abc-9def-0123456789ab'
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ autor_id: uuid, autor_nome: 'Maria Souza' })], next_cursor: null, has_more: false },
    } as any)
    const { container } = renderTela()
    expect(await screen.findByText('Maria Souza')).toBeTruthy()
    expect(container.textContent).not.toContain('f3a9c1d2')
    expect(screen.queryByTitle(uuid)).toBeNull()
  })

  it('15. link de tela é clicável; evento sem link não mostra aviso', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: {
        items: [
          evento({ registro_id: 'p1', origem: 'pais', link: '/plano/p1' }),
          evento({ registro_id: 'ev2', link: null }),
        ],
        next_cursor: null,
        has_more: false,
      },
    } as any)
    renderTela()
    const link = await screen.findByRole('link', { name: 'Ver detalhe' })
    expect(link.getAttribute('href')).toBe('/plano/p1')
    expect(screen.getAllByRole('link', { name: 'Ver detalhe' })).toHaveLength(1)
    expect(screen.queryByText('Detalhe ainda não disponível')).toBeNull()
  })

  it('16. navegação Residentes → Prontuário ao clicar no card', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE] } as any)
    render(
      <MemoryRouter initialEntries={['/residentes']}>
        <Routes>
          <Route path="/residentes" element={<Residentes />} />
          <Route path="/residentes/:id" element={<ResidenteProntuario />} />
        </Routes>
      </MemoryRouter>,
    )
    const card = await screen.findByText('Maria da Silva')
    // A ficha abre na aba Hoje (UX-NAV-3), que também consulta plantão e sinais:
    // as respostas passam a ser por URL, não pela ordem das chamadas.
    mockGet.mockImplementation(((url: string) => {
      if (url === '/residentes/r1') return Promise.resolve({ data: RESIDENTE })
      if (url === '/residentes/r1/prontuario') return Promise.resolve({ data: { items: [], next_cursor: null, has_more: false } })
      return Promise.resolve({ data: [] })
    }) as any)
    await user.click(card)
    expect(await screen.findByRole('heading', { name: 'Maria da Silva' })).toBeTruthy()
  })

  it('17. retorno Prontuário → Residentes pelo link "← Residentes"', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    render(
      <MemoryRouter initialEntries={['/residentes/r1?aba=linha-do-tempo']}>
        <Routes>
          <Route path="/residentes" element={<div>TELA-RESIDENTES</div>} />
          <Route path="/residentes/:id" element={<ResidenteProntuario />} />
        </Routes>
      </MemoryRouter>,
    )
    await screen.findByText('Nenhum evento encontrado')
    await user.click(screen.getByText('← Residentes'))
    expect(await screen.findByText('TELA-RESIDENTES')).toBeTruthy()
  })

  it('18. filtro mobile reutiliza o Modal existente (role=dialog, aria-modal)', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    renderTela()
    await screen.findByText('Nenhum evento encontrado')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))
    const dialog = screen.getByRole('dialog', { name: 'Filtrar prontuário' })
    expect(dialog.getAttribute('aria-modal')).toBe('true')
    within(dialog).getByRole('button', { name: 'Aplicar' })
  })

  it('19. impede pedidos simultâneos de "carregar mais"', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento()], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    const botao = await screen.findByRole('button', { name: 'Carregar mais' })

    let resolver: (v: any) => void = () => {}
    mockGet.mockImplementationOnce(() => new Promise(r => { resolver = r }))
    await user.click(botao)
    await user.click(screen.getByRole('button', { name: 'Carregando…' }))
    resolver({ data: { items: [], next_cursor: null, has_more: false } })
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(3))
  })

  it('20. trocar filtro reseta o cursor e substitui a lista', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento()], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    await screen.findByText('Avaliação funcional')

    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ registro_id: 'ev2', resumo: 'Segunda avaliação' })], next_cursor: 'cursor-2', has_more: true },
    } as any)
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }))
    await screen.findByText('Segunda avaliação')

    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ registro_id: 'ev3', resumo: 'Após o filtro' })], next_cursor: null, has_more: false },
    } as any)
    await user.selectOptions(screen.getAllByRole('combobox')[0], 'medicacao')
    await screen.findByText('Após o filtro')

    // params exatos: cursor volta a ausente e nada de tenant/autoria/executor é enviado
    expect(mockGet).toHaveBeenLastCalledWith('/residentes/r1/prontuario', {
      params: {
        categoria: 'medicacao',
        origem: undefined,
        desde: undefined,
        ate: undefined,
        incluir_movimentacoes: true,
        limit: 20,
        cursor: undefined,
      },
    })
    // lista substituída, não anexada
    expect(screen.queryByText('Avaliação funcional')).toBeNull()
    expect(screen.queryByText('Segunda avaliação')).toBeNull()
  })

  it('21. período vira o instante UTC do dia em São Paulo, sem deslocar o dia', async () => {
    const vazio = { data: { items: [], next_cursor: null, has_more: false } }
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce(vazio as any) // carga inicial
    mockGet.mockResolvedValueOnce(vazio as any) // troca de "De"
    mockGet.mockResolvedValueOnce(vazio as any) // troca de "Até"
    renderTela()
    await screen.findByText('Nenhum evento encontrado')

    fireEvent.change(screen.getAllByLabelText('De')[0], { target: { value: '2026-05-10' } })
    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith(
        '/residentes/r1/prontuario',
        expect.objectContaining({ params: expect.objectContaining({ desde: '2026-05-10T03:00:00.000Z' }) }),
      ),
    )

    fireEvent.change(screen.getAllByLabelText('Até')[0], { target: { value: '2026-05-10' } })
    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith(
        '/residentes/r1/prontuario',
        expect.objectContaining({ params: expect.objectContaining({ ate: '2026-05-11T02:59:59.999Z' }) }),
      ),
    )
  })

  it('22. resposta fora de ordem não sobrescreve o filtro mais recente', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [evento()], next_cursor: null, has_more: false } } as any)
    renderTela()
    await screen.findByText('Avaliação funcional')

    // primeira troca de filtro fica pendente
    let resolverPrimeira: (v: any) => void = () => {}
    mockGet.mockImplementationOnce(() => new Promise(r => { resolverPrimeira = r }))
    await user.selectOptions(screen.getAllByRole('combobox')[0], 'clinico')

    // segunda troca responde antes
    mockGet.mockResolvedValueOnce({
      data: { items: [evento({ registro_id: 'ev-final', resumo: 'Resultado do último filtro' })], next_cursor: null, has_more: false },
    } as any)
    await user.selectOptions(screen.getAllByRole('combobox')[1], 'sinal_vital')
    await screen.findByText('Resultado do último filtro')

    // a requisição superada responde por último e deve ser descartada
    resolverPrimeira({
      data: { items: [evento({ registro_id: 'ev-obsoleto', resumo: 'Resultado obsoleto' })], next_cursor: null, has_more: false },
    })
    await new Promise(r => setTimeout(r, 0))
    expect(screen.queryByText('Resultado obsoleto')).toBeNull()
    expect(screen.getByText('Resultado do último filtro')).toBeTruthy()
  })

  it('23. cursor inválido (400) limpa a paginação e impede repetir a chamada', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento()], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    await screen.findByText('Avaliação funcional')

    mockGet.mockRejectedValueOnce({ response: { status: 400 } })
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }))

    expect(await screen.findByText('A navegação expirou. Reaplique os filtros para continuar.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).toBeNull()
    expect(screen.getByText('Avaliação funcional')).toBeTruthy()
  })

  it('24. falha transitória (500) na paginação mantém o botão para nova tentativa', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento()], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    await screen.findByText('Avaliação funcional')

    mockGet.mockRejectedValueOnce({ response: { status: 500 } })
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }))

    expect(await screen.findByText('Não foi possível carregar o prontuário agora.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Carregar mais' })).toBeTruthy()
  })

  it('25. paginação fica indisponível durante a troca de filtro e volta com o cursor novo', async () => {
    const user = userEvent.setup()
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({
      data: { items: [evento()], next_cursor: 'cursor-1', has_more: true },
    } as any)
    renderTela()
    await screen.findByText('Avaliação funcional')
    expect(screen.getByRole('button', { name: 'Carregar mais' })).toBeTruthy()

    // troca de filtro em voo: a lista anterior continua visível, mas a paginação dela não vale mais
    let resolver: (v: any) => void = () => {}
    mockGet.mockImplementationOnce(() => new Promise(r => { resolver = r }))
    await user.selectOptions(screen.getAllByRole('combobox')[0], 'medicacao')

    expect(screen.getByText('Avaliação funcional')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).toBeNull()

    resolver({
      data: { items: [evento({ registro_id: 'ev2', resumo: 'Resultado filtrado' })], next_cursor: 'cursor-2', has_more: true },
    })
    await screen.findByText('Resultado filtrado')

    // a paginação volta ligada ao novo conjunto, nunca ao cursor anterior
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }))
    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith(
        '/residentes/r1/prontuario',
        expect.objectContaining({ params: expect.objectContaining({ cursor: 'cursor-2' }) }),
      ),
    )
  })

  it('26. nome do residente nunca e cortado (quebra linha) e tem o nome completo em title', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    renderTela()
    const titulo = await screen.findByRole('heading', { name: 'Maria da Silva' })

    // UX-NAV-3: o cabeçalho é uma faixa em largura total; o nome quebra em vez de cortar.
    expect(titulo.className).not.toMatch(/(^|\s)(lg:)?truncate(\s|$)/)
    expect(titulo.className).toContain('wrap-break-word')
    expect(titulo.getAttribute('title')).toBe('Maria da Silva')
  })

  it('27. link de retorno tem alvo de toque de 44px', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    renderTela()
    await screen.findByText('Nenhum evento encontrado')

    const voltar = screen.getByText('← Residentes')
    expect(voltar.className).toContain('min-h-[44px]')
    expect(voltar.className).toContain('items-center')
  })

  it('28. avatar decorativo do cabecalho (AvatarResidente, M4) e marcado como aria-hidden', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    const { container } = renderTela()

    // O h1 continua acessivel: o avatar e irmao dele, nao ancestral.
    expect(await screen.findByRole('heading', { name: 'Maria da Silva' })).toBeTruthy()
    const avatar = container.querySelector('[aria-hidden="true"]')
    expect(avatar?.textContent).toBe('MS')
  })

  it('29. nome acessivel do card nao comeca com a inicial duplicada', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE] } as any)
    render(
      <MemoryRouter initialEntries={['/residentes']}>
        <Routes>
          <Route path="/residentes" element={<Residentes />} />
        </Routes>
      </MemoryRouter>,
    )
    // Ancorado no inicio: sem aria-hidden o nome acessivel seria "MMaria da Silva...".
    const card = await screen.findByRole('link', { name: /^Maria da Silva/ })
    expect(card.getAttribute('href')).toBe('/residentes/r1')
  })

  it('30. container do nome nao deixa o nome estourar o cartao', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    renderTela()
    const titulo = await screen.findByRole('heading', { name: 'Maria da Silva' })

    // UX-NAV-3: o nome fica numa coluna flex-1 com min-w-0; sem isso a palavra longa
    // empurraria a foto e as ações para fora do cartão.
    const containerDoNome = titulo.parentElement!
    expect(containerDoNome.className).toContain('min-w-0')
    expect(containerDoNome.parentElement!.className).toContain('min-w-0')
    expect(containerDoNome.parentElement!.className).toContain('flex-1')
  })

  // Issue #34 — lista de residentes
  const RESIDENTE_LONGO = {
    id: 'r9',
    nome: 'Maria das Gracas Conceicao Albuquerque dos Santos Nascimento',
    situacao: 'ativo',
    data_nascimento: '1938-03-21',
    sexo: 'F',
    cpf: '12345678901',
    grau_dependencia: 'Grau II',
    alergias: 'Alergia a dipirona',
  }

  function renderListaResidentes() {
    return render(
      <MemoryRouter initialEntries={['/residentes']}>
        <Routes>
          <Route path="/residentes" element={<Residentes />} />
        </Routes>
      </MemoryRouter>,
    )
  }

  it('31. card do residente tem min-w-0 para nao esticar a coluna do grid', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    const link = await screen.findByRole('link', { name: /^Maria das Gracas/ })

    // O item do grid e o card, ancestral do link. Sem min-w-0 o `truncate` do nome eleva o
    // min-content da coluna e a pagina ganha rolagem lateral. jsdom nao faz layout e nao mede
    // isso: a prova em 360/390/430/768/1366px esta registrada na Issue #34.
    const card = link.parentElement!
    expect(card.className).toContain('card')
    expect(card.className).toContain('min-w-0')
  })

  it('32. nome acessivel do link traz so nome, situacao e data numerica', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    const link = await screen.findByRole('link', { name: /^Maria das Gracas/ })

    // getByRole computa o nome acessivel de verdade (respeita aria-hidden), ao contrario de
    // textContent. O que DEVE entrar:
    expect(screen.getByRole('link', { name: /ativo/ })).toBe(link)
    // Data em formato numerico. A regex era frouxa de proposito enquanto formatDate deslocava
    // datas-so-data em um dia por fuso; corrigido na Issue #35, o valor exato pode ser travado.
    expect(screen.getByRole('link', { name: /21\/03\/1938/ })).toBe(link)

    // O que NAO pode entrar:
    expect(screen.queryByRole('link', { name: /CPF/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /Grau II/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /[Aa]lergia/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /• F/ })).toBeNull()
  })

  it('33. alergia fica fora do link, porem visivel e acessivel', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    const link = await screen.findByRole('link', { name: /^Maria das Gracas/ })

    // Informacao clinica de seguranca: nao pode receber aria-hidden nem sumir do leitor de tela.
    // #344 (D6): o texto antigo do cadastro aparece rotulado como anotacao, nao como alergia oficial.
    const alergia = screen.getByText('Alergias (anotação anterior): Alergia a dipirona')
    expect(alergia.closest('a')).toBeNull()
    expect(alergia.closest('[aria-hidden="true"]')).toBeNull()
    expect(link.contains(alergia)).toBe(false)
  })

  it('34. sexo e icone de alerta ficam marcados como decorativos', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    await screen.findByRole('link', { name: /^Maria das Gracas/ })

    const decorativos = [...document.querySelectorAll('[aria-hidden="true"]')].map(e => e.textContent?.trim())
    expect(decorativos).toContain('MN')       // avatar (iniciais do AvatarResidente, UX-GRAU)
    expect(decorativos).toContain('• F')      // sexo
    // UX-04 (#89): o ícone de alerta deixou de ser emoji e virou SVG — continua decorativo.
    expect(document.querySelector('[data-icone="alerta"]')?.getAttribute('aria-hidden')).toBe('true')
  })

  // Os tres testes abaixo travam a area clicavel do card. jsdom nao faz layout, entao nenhum
  // deles mede pixels: o que travam e a estrutura que produz a area (overlay absoluto ancorado
  // no card). A medicao real foi feita no navegador e esta registrada na Issue #34.

  it('35. o link cobre o card inteiro por overlay, nao so a faixa de identificacao', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    const link = await screen.findByRole('link', { name: /^Maria das Gracas/ })
    const card = link.parentElement!

    // O overlay so cobre o card se o card for o bloco de contencao do absolute.
    expect(card.className).toContain('relative')
    expect(link.className).toContain('after:absolute')
    expect(link.className).toContain('after:inset-0')
    // ...e se nada entre o link e o card criar um bloco de contencao intermediario.
    expect(link.parentElement).toBe(card)

    // O conteudo que saiu do link continua dentro do card e, portanto, sob o overlay:
    // clicar na alergia navega, como acontecia antes da Issue #34.
    expect(card.contains(screen.getByText('Alergias (anotação anterior): Alergia a dipirona'))).toBe(true)
    // UX-GRAU: o campo legado `grau_dependencia` do cadastro nao aparece mais na lista;
    // o grau exibido e o oficial (teste em UXGRAU2.test.tsx), que tambem fica no card.
    expect(screen.queryByText('Grau II')).toBeNull()
  })

  it('36. na lista de Residentes, a sombra de hover acompanha a area navegavel do card', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    const link = await screen.findByRole('link', { name: /^Maria das Gracas/ })
    const card = link.parentElement!

    // Regra deste card, nao regra geral: na lista de Residentes a unica interacao e navegar,
    // entao a sombra de hover — que cobre o card inteiro — promete clique em toda a superficie
    // e a area navegavel tem de acompanhar. Outros cards do projeto (FuncionarioCard,
    // UsuariosSection, Equipe) usam a mesma sombra sem navegar: la eles contem botoes, e a
    // sombra indica "card com acoes". Nada aqui afirma que todo card com hover navega inteiro.
    //
    // As tres assercoes sao obrigatorias: como implicacao condicional, remover a sombra deixaria
    // o teste verde sem afirmar nada.
    expect(card.className).toContain('hover:shadow-cardHover')
    expect(card.className).toContain('relative')
    expect(link.className).toContain('after:inset-0')
  })

  it('37. o anel de foco e desenhado no overlay, cobrindo a area clicavel real', async () => {
    mockGet.mockResolvedValueOnce({ data: [RESIDENTE_LONGO] } as any)
    renderListaResidentes()
    const link = await screen.findByRole('link', { name: /^Maria das Gracas/ })

    // O anel continua disparado pelo elemento interativo (o proprio <a>), mas pintado no
    // pseudo-elemento: um anel so na faixa visivel indicaria uma area menor que a clicavel.
    expect(link.className).toContain('focus-visible:after:ring-2')
    expect(link.className).not.toMatch(/(^|\s)focus-visible:ring-2/)
  })

  // Issue #35 — data de calendario nao pode sofrer conversao de fuso

  it('38. data de nascimento no cabecalho e a cadastrada, sem deslocar o dia', async () => {
    mockGet.mockResolvedValueOnce({ data: RESIDENTE } as any)
    mockGet.mockResolvedValueOnce({ data: { items: [], next_cursor: null, has_more: false } } as any)
    renderTela()
    const titulo = await screen.findByRole('heading', { name: 'Maria da Silva' })
    // Escopo no card do cabecalho: `screen` varreria a tela inteira e o teste passaria com a
    // data vindo de qualquer outro lugar, afirmando mais do que verifica.
    const cabecalho = titulo.closest<HTMLElement>('.card')!

    // RESIDENTE.data_nascimento e '1940-05-10'. Antes da #35 o cabecalho exibia 09/05/1940:
    // formatDate convertia a data-so-data para Sao Paulo e recuava um dia. Diferente do teste
    // 32, que cobre a lista, este cobre ResidenteCabecalho.tsx — o segundo consumidor.
    expect(within(cabecalho).getByText(/10\/05\/1940/)).toBeTruthy()
  })
})
