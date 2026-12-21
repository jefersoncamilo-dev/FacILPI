import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { PermissoesProvider } from '../context/PermissoesContext'
import { Pais } from '../pages/Pais'
import { PaisDetalhe } from '../pages/PaisDetalhe'
import { api } from '../services/api'
import { contextApi } from '../services/context'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() } }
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
const mockPatch = vi.mocked(api.patch)
const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

const item = (id: string, descricao: string, extra: Record<string, unknown> = {}) => ({ id, descricao, situacao: 'ativa', ...extra })
const plano = (p: Record<string, unknown>) => ({
  residente_id: 'r1', versao: 1, objetivos: null, data_inicial: '2026-09-01', data_final: null, situacao: 'rascunho',
  revisor_funcionario_id: null, aprovador_funcionario_id: null, revisado_em: null, aprovado_em: null,
  motivo_encerramento: null, encerrado_em: null, anterior_id: null, motivo_versao: null, superseded_by: null,
  created_at: '2026-09-01T10:00:00Z', necessidades: [], metas: [], intervencoes: [], ...p,
})
const COMPLETO = {
  necessidades: [item('n1', 'Risco de queda', { categoria: 'Mobilidade', origem: 'manual' })],
  metas: [item('m1', 'Zero quedas no trimestre')],
  intervencoes: [item('i1', 'Acompanhar deambulação', { necessidade_id: 'n1', frequencia: 'Diária' })],
}
const RESIDENTES = [{ id: 'r1', nome: 'Antônia Ribeiro' }, { id: 'r2', nome: 'Benedito Carvalho' }]
const EQUIPE = [{ id: 'f1', nome: 'Enf. Carla Souza', situacao: 'ativo', cargo: 'Enfermeira' }, { id: 'f2', nome: 'Desligado', situacao: 'inativo' }]
const TUDO = ['planos_cuidados:ler', 'planos_cuidados:criar', 'planos_cuidados:atualizar', 'planos_cuidados:revisar',
  'planos_cuidados:aprovar', 'planos_cuidados:encerrar', 'residentes:ler', 'funcionarios:ler']

let propostas: Record<string, unknown>[] = []

function responde(planos: Record<string, unknown>[] | { response: unknown } | Error) {
  mockGet.mockImplementation((url: string) => {
    const de = (x: unknown) => (x instanceof Error || (x as any)?.response ? Promise.reject(x) : Promise.resolve({ data: x } as any))
    if (url === '/planos-cuidados/') return de(planos)
    const um = url.match(/^\/planos-cuidados\/(\w+)$/)
    if (um && Array.isArray(planos)) {
      const p = planos.find(x => x.id === um[1])
      return p ? de(p) : de({ response: { status: 404 } })
    }
    if (url === '/residentes/') return de(RESIDENTES)
    if (url.startsWith('/residentes/')) return de(RESIDENTES.find(r => url.endsWith(r.id)))
    if (url === '/funcionarios/') return de(EQUIPE)
    if (url === '/pais-propostas/') return de(propostas)
    throw new Error(`URL inesperada: ${url}`)
  })
}

function Local() {
  const l = useLocation()
  return <p data-testid="local">{l.pathname}{l.search}</p>
}

function renderEm(rota: string, permissoes = TUDO) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', permissoes } } as any)
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[rota]}>
        <PermissoesProvider>
          <Routes>
            <Route path="/plano" element={<Pais />} />
            <Route path="/plano/:id" element={<PaisDetalhe />} />
          </Routes>
          <Local />
        </PermissoesProvider>
      </MemoryRouter>
    </AuthProvider>,
  )
}

beforeEach(() => {
  localStorage.clear()
  vi.clearAllMocks()
  propostas = []
})

describe('PAIS — lista', () => {
  it('um cartão por residente com o plano vigente (ou a versão mais recente) e filtro por situação', async () => {
    const user = userEvent.setup()
    responde([
      plano({ id: 'p1', situacao: 'substituido', versao: 1 }),
      plano({ id: 'p2', situacao: 'vigente', versao: 2, ...COMPLETO }),
      plano({ id: 'p3', situacao: 'rascunho', versao: 3 }),
      plano({ id: 'p4', residente_id: 'r2', situacao: 'em_elaboracao' }),
    ])
    renderEm('/plano')
    const antonia = (await screen.findByText('Antônia Ribeiro')).closest('a')!
    expect(antonia.getAttribute('href')).toBe('/plano/p2')
    expect(within(antonia).getByText('Vigente')).toBeTruthy()
    expect(within(antonia).getByText(/Versão 2 · 3 versões/)).toBeTruthy()
    expect(within(antonia).getByText(/1 necessidade, 1 meta, 1 intervenção/)).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Vigentes' }))
    expect(screen.queryByText('Benedito Carvalho')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Em andamento' }))
    expect(screen.getByText('Benedito Carvalho')).toBeTruthy()
    expect(screen.queryByText('Antônia Ribeiro')).toBeNull()
  })

  it('?residente= restringe ao residente; 403 e falha não viram "nenhum plano"', async () => {
    responde([plano({ id: 'p1' }), plano({ id: 'p4', residente_id: 'r2' })])
    const filtrada = renderEm('/plano?residente=r2')
    expect(await screen.findByText('Benedito Carvalho')).toBeTruthy()
    expect(screen.queryByText('Antônia Ribeiro')).toBeNull()
    filtrada.unmount()

    responde({ response: { status: 403, data: { detail: 'x' } } })
    const sem = renderEm('/plano')
    expect(await screen.findByText('Seu perfil não acessa o Plano de Cuidados (PAIS). Fale com a coordenação.')).toBeTruthy()
    sem.unmount()
    responde(new Error('rede'))
    renderEm('/plano')
    expect(await screen.findByText('Não foi possível carregar os planos')).toBeTruthy()
    expect(screen.queryByText('Nenhum plano de cuidados ainda')).toBeNull()
  })

  it('novo PAIS cria rascunho e abre o detalhe; sem permissão de criar, não há botão', async () => {
    const user = userEvent.setup()
    responde([])
    mockPost.mockResolvedValueOnce({ data: plano({ id: 'novo', residente_id: 'r2' }) } as any)
    const tela = renderEm('/plano')
    await user.click((await screen.findAllByRole('button', { name: /Novo PAIS/ }))[0])
    const dialog = within(await screen.findByRole('dialog'))
    await user.selectOptions(dialog.getByLabelText('Residente'), 'r2')
    await user.clear(dialog.getByLabelText('Início'))
    await user.type(dialog.getByLabelText('Início'), '2026-09-20')
    await user.click(dialog.getByRole('button', { name: 'Criar rascunho' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/', { residente_id: 'r2', data_inicial: '2026-09-20' })
    await waitFor(() => expect(screen.getByTestId('local').textContent).toBe('/plano/novo'))
    tela.unmount()

    responde([])
    renderEm('/plano', ['planos_cuidados:ler', 'residentes:ler'])
    expect(await screen.findByText('Nenhum plano de cuidados ainda')).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('button', { name: /Novo PAIS/ })).toBeNull())
  })
})

describe('PAIS — ciclo no detalhe', () => {
  it('rascunho: adiciona e remove itens e inicia a elaboração', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', ...COMPLETO })])
    mockPost.mockResolvedValue({ data: {} } as any)
    mockPatch.mockResolvedValue({ data: {} } as any)
    renderEm('/plano/p1')
    const necessidades = within(await screen.findByRole('region', { name: 'Necessidades' }))
    expect(necessidades.getByText('Mobilidade')).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Intervenções' })).getByText(/para: Risco de queda/)).toBeTruthy()

    await user.click(necessidades.getByRole('button', { name: /Adicionar/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await user.type(dialog.getByLabelText('Descrição'), '  Desidratação  ')
    await user.type(dialog.getByLabelText('Categoria'), 'Nutrição')
    await user.click(dialog.getByRole('button', { name: 'Adicionar' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/necessidades', { descricao: 'Desidratação', categoria: 'Nutrição' })

    await user.click(within(screen.getByRole('region', { name: 'Metas' })).getByRole('button', { name: /Remover meta/ }))
    expect(mockPatch).toHaveBeenCalledWith('/planos-cuidados/p1/metas/m1', { situacao: 'inativa' })

    await user.click(within(screen.getByRole('region', { name: 'Próxima etapa' })).getByRole('button', { name: 'Iniciar elaboração' }))
    expect(mockPatch).toHaveBeenCalledWith('/planos-cuidados/p1', { situacao: 'em_elaboracao' })
    expect(await screen.findByText('Elaboração iniciada.')).toBeTruthy()
  })

  it('E3.6 (D42): gravidade e prioridade da lista; meta ligada à necessidade; texto antigo marcado, não apagado', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', ...COMPLETO,
      necessidades: [item('n1', 'Risco de queda', { gravidade: 'grave à noite', origem: 'manual' })],
      intervencoes: [item('i1', 'Acompanhar deambulação', { prioridade: 'alta' })],
      metas: [item('m1', 'Zero quedas', { necessidade_id: 'n1' })] })])
    mockPost.mockResolvedValue({ data: {} } as any)
    renderEm('/plano/p1')
    const necessidades = within(await screen.findByRole('region', { name: 'Necessidades' }))
    expect(necessidades.getByText(/gravidade "grave à noite" \(anotação anterior, não classificada\)/)).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Intervenções' })).getByText(/prioridade Alta/)).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Metas' })).getByText(/para: Risco de queda/)).toBeTruthy()

    await user.click(necessidades.getByRole('button', { name: /Adicionar/ }))
    let dialog = within(await screen.findByRole('dialog'))
    const gravidade = dialog.getByLabelText('Gravidade') as HTMLSelectElement
    expect([...gravidade.options].map(o => o.text)).toEqual(['Não informada', 'Baixa', 'Média', 'Alta'])
    await user.type(dialog.getByLabelText('Descrição'), 'Desidratação')
    await user.selectOptions(gravidade, 'media')
    await user.click(dialog.getByRole('button', { name: 'Adicionar' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/necessidades', { descricao: 'Desidratação', gravidade: 'media' })

    await user.click(within(screen.getByRole('region', { name: 'Metas' })).getByRole('button', { name: /Adicionar/ }))
    dialog = within(await screen.findByRole('dialog'))
    await user.type(dialog.getByLabelText('Descrição'), 'Hidratar 2 L/dia')
    await user.selectOptions(dialog.getByLabelText('Atende à necessidade (opcional)'), 'n1')
    await user.click(dialog.getByRole('button', { name: 'Adicionar' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/metas', { descricao: 'Hidratar 2 L/dia', necessidade_id: 'n1' })
  })

  it('#417 (P18): frequência, perfil responsável e refeição saem da lista', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'em_elaboracao', necessidades: [], metas: [],
      intervencoes: [item('i1', 'Oferecer almoço', { frequencia: 'diaria', perfil_responsavel: 'nutricionista', refeicao: 'ALMOCO' }),
        item('i2', 'Banho', { frequencia: '2x ao dia', perfil_responsavel: 'Cuidadores' })] })])
    mockPost.mockResolvedValue({ data: {} } as any)
    renderEm('/plano/p1')
    const regiao = within(await screen.findByRole('region', { name: 'Intervenções' }))
    expect(regiao.getByText(/Diária · Nutrição · refeição: Almoço/)).toBeTruthy()
    // Texto anterior à lista segue legível.
    expect(regiao.getByText(/2x ao dia · Cuidadores/)).toBeTruthy()

    await user.click(regiao.getByRole('button', { name: /Adicionar/ }))
    const dialog = within(await screen.findByRole('dialog'))
    const opcoes = (rotulo: string) => [...(dialog.getByLabelText(rotulo) as HTMLSelectElement).options].map(o => o.text)
    expect(opcoes('Frequência')).toEqual(['Não informada', 'Diária', 'Semanal', 'Quinzenal', 'Mensal', 'Trimestral', 'Sob demanda'])
    expect(opcoes('Perfil responsável')).toEqual(['Não informado', 'Enfermagem', 'Médico', 'RT', 'Fisioterapia', 'Nutrição', 'Psicologia', 'Serviço Social'])
    expect(opcoes('É refeição?')).toEqual(['Não é refeição', 'Desjejum', 'Colação', 'Almoço', 'Lanche da tarde', 'Jantar', 'Ceia'])
    await user.type(dialog.getByLabelText('Descrição'), 'Oferecer o jantar')
    await user.selectOptions(dialog.getByLabelText('Frequência'), 'diaria')
    await user.selectOptions(dialog.getByLabelText('Perfil responsável'), 'enfermagem')
    await user.selectOptions(dialog.getByLabelText('É refeição?'), 'JANTAR')
    await user.click(dialog.getByRole('button', { name: 'Adicionar' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/intervencoes',
      { descricao: 'Oferecer o jantar', frequencia: 'diaria', perfil_responsavel: 'enfermagem', refeicao: 'JANTAR' })
  })

  it('S6.2 (#466): tipo de cuidado sai da lista, aparece no item e vai no envio; vazio não vai', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'em_elaboracao', necessidades: [], metas: [],
      intervencoes: [item('i1', 'Trocar fralda', { frequencia: 'diaria', tipo_cuidado: 'troca_fralda' })] })])
    mockPost.mockResolvedValue({ data: {} } as any)
    renderEm('/plano/p1')
    const regiao = within(await screen.findByRole('region', { name: 'Intervenções' }))
    expect(regiao.getByText(/Diária · tipo: Troca de fralda/)).toBeTruthy()

    await user.click(regiao.getByRole('button', { name: /Adicionar/ }))
    const dialog = within(await screen.findByRole('dialog'))
    const opcoes = [...(dialog.getByLabelText('Tipo de cuidado') as HTMLSelectElement).options].map(o => o.text)
    expect(opcoes).toEqual(['Não informado', 'Banho', 'Troca de fralda', 'Mudança de decúbito', 'Alimentação', 'Controle hídrico', 'Outro'])
    await user.type(dialog.getByLabelText('Descrição'), 'Mudar de posição')
    await user.selectOptions(dialog.getByLabelText('Tipo de cuidado'), 'mudanca_decubito')
    await user.click(dialog.getByRole('button', { name: 'Adicionar' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/intervencoes',
      { descricao: 'Mudar de posição', tipo_cuidado: 'mudanca_decubito' })
  })

  it('E2.3: revisão grava quem está logado, sem lista de nomes', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'em_elaboracao', ...COMPLETO })])
    mockPost.mockResolvedValue({ data: {} } as any)
    renderEm('/plano/p1')
    const etapa = within(await screen.findByRole('region', { name: 'Próxima etapa' }))
    expect(etapa.queryByRole('combobox')).toBeNull()
    expect(etapa.getByText('A revisão fica registrada em seu nome.')).toBeTruthy()
    await user.click(etapa.getByRole('button', { name: 'Registrar revisão' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/revisar')
  })

  it('E2.3: revisor e aprovador aparecem pelo nome vindo do backend', async () => {
    responde([plano({ id: 'p1', situacao: 'aprovado', ...COMPLETO, revisado_em: '2026-09-01T12:00:00Z',
      aprovado_em: '2026-09-02T12:00:00Z', revisor_nome: 'Dra. Ana RT', aprovador_nome: 'Dra. Ana RT' })])
    renderEm('/plano/p1')
    expect(await screen.findByText(/Revisado em .* por Dra\. Ana RT/)).toBeTruthy()
    expect(screen.getByText(/Aprovado em .* por Dra\. Ana RT/)).toBeTruthy()
  })

  it('#473: aprovador com o registro profissional do ato da aprovação', async () => {
    responde([plano({ id: 'p1', situacao: 'vigente', ...COMPLETO, aprovado_em: '2026-09-02T12:00:00Z',
      aprovador_nome: 'Ana RT', aprovador_registro: 'COREN 111111/SP' })])
    renderEm('/plano/p1')
    expect(await screen.findByText(/Aprovado em .* por Ana RT \(COREN 111111\/SP\)/)).toBeTruthy()
  })

  it('aprovação: completude visível e botão bloqueado; erro do backend aparece com a mensagem dele', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'em_revisao', necessidades: COMPLETO.necessidades, metas: [], intervencoes: [] })])
    const incompleto = renderEm('/plano/p1')
    const etapa = within(await screen.findByRole('region', { name: 'Próxima etapa' }))
    expect(etapa.getByText(/Ao menos uma meta ativa — pendente/)).toBeTruthy()
    expect(etapa.getByRole('button', { name: 'Registrar aprovação' })).toHaveProperty('disabled', true)
    // sem conteúdo editável fora de rascunho/elaboração
    expect(screen.queryByRole('button', { name: /Adicionar/ })).toBeNull()
    incompleto.unmount()

    responde([plano({ id: 'p1', situacao: 'em_revisao', ...COMPLETO })])
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'Somente plano em revisao pode ser aprovado' } } })
    renderEm('/plano/p1')
    const etapa2 = within(await screen.findByRole('region', { name: 'Próxima etapa' }))
    await user.click(etapa2.getByRole('button', { name: 'Registrar aprovação' }))
    expect(await screen.findByText('Somente plano em revisao pode ser aprovado')).toBeTruthy()
  })

  it('P14: quem elaborou ou revisou é avisado antes e recebe a recusa do backend', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'em_revisao', ...COMPLETO })])
    const msg = 'Quem elaborou ou revisou este plano não pode aprová-lo. Peça a aprovação a outra pessoa habilitada (ex.: RT).'
    mockPost.mockRejectedValueOnce({ response: { status: 403, data: { detail: { code: 'SEGREGACAO_PAIS', message: msg } } } })
    renderEm('/plano/p1')
    const etapa = within(await screen.findByRole('region', { name: 'Próxima etapa' }))
    expect(etapa.getByText(/Quem elaborou ou revisou o plano não pode aprová-lo/)).toBeTruthy()
    await user.click(etapa.getByRole('button', { name: 'Registrar aprovação' }))
    expect(await screen.findByText(msg)).toBeTruthy()
  })

  it('E3.1: criar a nova versão mostra a v2 logo depois, sem recarregar', async () => {
    const user = userEvent.setup()
    const v2 = plano({ id: 'v2', situacao: 'rascunho', versao: 2, anterior_id: 'v1', motivo_versao: 'Reavaliação', ...COMPLETO })
    responde([plano({ id: 'v1', situacao: 'vigente', ...COMPLETO }), v2])
    mockPost.mockResolvedValueOnce({ data: v2 } as any)
    renderEm('/plano/v1')
    // v2 com servidor lento: enquanto não chega, nada da v1 no endereço da v2.
    let liberarV2: () => void = () => {}
    const original = mockGet.getMockImplementation()!
    mockGet.mockImplementation(((url: string) => url === '/planos-cuidados/v2'
      ? new Promise(res => { liberarV2 = () => res({ data: v2 }) }) : original(url)) as any)
    await user.click(await screen.findByRole('button', { name: /Criar nova versão/ }))
    const dialogo = within(await screen.findByRole('dialog'))
    await user.type(dialogo.getByLabelText('Motivo da nova versão'), 'Reavaliação')
    await user.click(dialogo.getByRole('button', { name: 'Criar nova versão' }))
    expect(await screen.findByLabelText('Carregando plano')).toBeTruthy()
    expect(screen.queryByText(/PAIS versão 1/)).toBeNull()
    liberarV2()
    expect(await screen.findByText(/PAIS versão 2/)).toBeTruthy()
    expect(screen.getByTestId('local').textContent).toBe('/plano/v2')
    expect(screen.queryByText(/PAIS versão 1/)).toBeNull()
  })

  it('nova versão aprovada não entra em vigência enquanto a anterior estiver vigente', async () => {
    responde([
      plano({ id: 'v1', situacao: 'vigente', ...COMPLETO }),
      plano({ id: 'v2', situacao: 'aprovado', versao: 2, anterior_id: 'v1', motivo_versao: 'Reavaliação', ...COMPLETO }),
    ])
    renderEm('/plano/v2')
    const etapa = within(await screen.findByRole('region', { name: 'Próxima etapa' }))
    expect(await etapa.findByText('A versão anterior ainda está vigente')).toBeTruthy()
    expect(etapa.getByRole('link', { name: 'versão 1' }).getAttribute('href')).toBe('/plano/v1')
    expect(etapa.getByRole('button', { name: 'Colocar em vigência' })).toHaveProperty('disabled', true)
    expect(screen.getByText('Motivo desta versão: Reavaliação')).toBeTruthy()
  })

  it('vigente: encerrar exige motivo e responsável; sem permissão, só leitura', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'vigente', ...COMPLETO })])
    mockPost.mockResolvedValue({ data: {} } as any)
    const gestao = renderEm('/plano/p1')
    await user.click(await screen.findByRole('button', { name: /Encerrar plano/ }))
    const dialog = within(await screen.findByRole('dialog'))
    await user.selectOptions(await dialog.findByLabelText('Responsável'), 'f1')
    await user.type(dialog.getByLabelText('Motivo do encerramento'), 'Alta da instituição')
    await user.click(dialog.getByRole('button', { name: 'Encerrar plano' }))
    expect(mockPost).toHaveBeenCalledWith('/planos-cuidados/p1/encerrar', { motivo: 'Alta da instituição', funcionario_id: 'f1' })
    gestao.unmount()

    renderEm('/plano/p1', ['planos_cuidados:ler', 'residentes:ler'])
    expect(await screen.findByRole('region', { name: 'Necessidades' })).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('button', { name: /Encerrar plano|Criar nova versão/ })).toBeNull())
    expect(screen.queryByRole('region', { name: 'Próxima etapa' })).toBeNull()
  })

  it('revalidação 16/12 (falha 5): vigente com versão seguinte já criada leva até ela, sem "Criar nova versão"', async () => {
    responde([
      plano({ id: 'v1', situacao: 'vigente', ...COMPLETO, sucessora_id: 'v2', sucessora_versao: 2 }),
      plano({ id: 'v2', situacao: 'aprovado', versao: 2, anterior_id: 'v1', ...COMPLETO }),
    ])
    renderEm('/plano/v1')
    const link = await screen.findByRole('link', { name: /Abrir a versão 2, já criada/ })
    expect(link.getAttribute('href')).toBe('/plano/v2')
    expect(screen.queryByRole('button', { name: /Criar nova versão/ })).toBeNull()
  })

  it('revalidação 16/12 (falha 5): recusa ao criar versão aparece com a mensagem do servidor', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'v1', situacao: 'vigente', ...COMPLETO })])
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: {
      code: 'PAIS_CONFLITO', message: 'Este plano já tem uma versão mais nova (versão 2). Abra a versão mais nova para continuar ou criar a próxima.' } } } })
    renderEm('/plano/v1')
    await user.click(await screen.findByRole('button', { name: /Criar nova versão/ }))
    const dialogo = within(await screen.findByRole('dialog'))
    await user.type(dialogo.getByLabelText('Motivo da nova versão'), 'Reavaliação')
    await user.click(dialogo.getByRole('button', { name: 'Criar nova versão' }))
    expect(await screen.findByText(/já tem uma versão mais nova \(versão 2\)/)).toBeTruthy()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('revalidação 16/12 (falha 11): sem funcionarios:ler a tela não pede a equipe', async () => {
    responde([plano({ id: 'p1', situacao: 'vigente', ...COMPLETO })])
    renderEm('/plano/p1', ['planos_cuidados:ler', 'residentes:ler', 'pais_propostas:criar'])
    expect(await screen.findByRole('region', { name: 'Necessidades' })).toBeTruthy()
    expect(mockGet.mock.calls.some(c => c[0] === '/funcionarios/')).toBe(false)
  })

  it('plano de outra ILPI (404) não vaza existência', async () => {
    responde([])
    renderEm('/plano/xyz')
    expect(await screen.findByText('Plano não encontrado')).toBeTruthy()
  })
})

describe('E5.2 (P24) — propostas da equipe multidisciplinar', () => {
  const PROPOSTA = {
    id: 'pp1', residente_id: 'r1', tipo: 'meta', descricao: 'Caminhar 50 m com andador', justificativa: 'Avaliação de dezembro',
    indicador: 'Distância', valor_esperado: '50 m', prazo: null, frequencia: null, horario: null, perfil_responsavel: null, instrucoes: null,
    autor_nome: 'Fisio Sintética', autor_perfil: 'Fisioterapeuta', created_at: '2026-12-10T12:00:00Z', situacao: 'pendente',
    decidido_por_nome: null, decidido_em: null, motivo_decisao: null, plano_destino_id: null,
  }
  const FISIO = ['planos_cuidados:ler', 'planos_cuidados:propor', 'residentes:ler']

  it('Fisio propõe meta; o corpo não leva autor nem tenant; a proposta não aparece como meta do plano', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'em_elaboracao' })])
    mockPost.mockResolvedValue({ data: PROPOSTA } as any)
    renderEm('/plano/p1', FISIO)
    await user.click(await screen.findByRole('button', { name: /Propor meta ou intervenção/ }))
    await user.type(screen.getByLabelText('Descrição da meta'), 'Caminhar 50 m com andador')
    await user.type(screen.getByLabelText('Indicador (opcional)'), 'Distância')
    await user.click(screen.getByRole('button', { name: 'Enviar proposta' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/pais-propostas/', {
      residente_id: 'r1', tipo: 'meta', descricao: 'Caminhar 50 m com andador', indicador: 'Distância',
    }))
    expect(await screen.findByText(/entra no plano quando a RT aceitar/)).toBeTruthy()
    // Fisio não decide, nem edita o plano.
    expect(screen.queryByRole('button', { name: 'Aceitar' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Adicionar' })).toBeNull()
  })

  it('Intervenção não envia campos de meta', async () => {
    const user = userEvent.setup()
    responde([plano({ id: 'p1', situacao: 'vigente' })])
    mockPost.mockResolvedValue({ data: PROPOSTA } as any)
    renderEm('/plano/p1', FISIO)
    await user.click(await screen.findByRole('button', { name: /Propor meta ou intervenção/ }))
    await user.type(screen.getByLabelText('Descrição da meta'), 'x')
    await user.click(screen.getByText('Intervenção', { selector: 'label' }))
    expect(screen.queryByLabelText('Indicador (opcional)')).toBeNull()
    await user.clear(screen.getByLabelText('Descrição da intervenção'))
    await user.type(screen.getByLabelText('Descrição da intervenção'), 'Treino de marcha')
    await user.selectOptions(screen.getByLabelText('Frequência (opcional)'), 'diaria')
    await user.click(screen.getByRole('button', { name: 'Enviar proposta' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/pais-propostas/', {
      residente_id: 'r1', tipo: 'intervencao', descricao: 'Treino de marcha', frequencia: 'diaria',
    }))
  })

  it('RT aceita (o plano recarrega) e recusa com motivo; a decidida mostra quem decidiu', async () => {
    const user = userEvent.setup()
    propostas = [PROPOSTA, { ...PROPOSTA, id: 'pp2', descricao: 'Treino de equilíbrio', situacao: 'recusada',
      decidido_por_nome: 'RT Sintética', decidido_em: '2026-12-11T12:00:00Z', motivo_decisao: 'Já previsto' }]
    responde([plano({ id: 'p1', situacao: 'em_elaboracao' })])
    mockPost.mockResolvedValue({ data: {} } as any)
    renderEm('/plano/p1')
    const secao = await screen.findByRole('region', { name: 'Propostas da equipe' })
    expect(await within(secao).findByText('Caminhar 50 m com andador')).toBeTruthy()
    expect(within(secao).getByText(/Recusada por RT Sintética/)).toBeTruthy()
    expect(within(secao).getByText(/Motivo: Já previsto/)).toBeTruthy()
    expect(within(secao).queryByRole('button', { name: /Propor/ })).toBeNull()

    const lidas = mockGet.mock.calls.filter(c => c[0] === '/planos-cuidados/p1').length
    await user.click(within(secao).getByRole('button', { name: 'Aceitar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/pais-propostas/pp1/aceitar'))
    await waitFor(() => expect(mockGet.mock.calls.filter(c => c[0] === '/planos-cuidados/p1').length).toBeGreaterThan(lidas))

    await user.click(within(secao).getByRole('button', { name: 'Recusar' }))
    const motivo = await screen.findByLabelText('Motivo da recusa')
    expect((screen.getByRole('button', { name: 'Recusar proposta' }) as HTMLButtonElement).disabled).toBe(true)
    await user.type(motivo, 'Fora do objetivo')
    await user.click(screen.getByRole('button', { name: 'Recusar proposta' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/pais-propostas/pp1/recusar', { motivo: 'Fora do objetivo' }))
  })

  it('plano vigente: a RT é avisada de que aceitar pede nova versão', async () => {
    propostas = [PROPOSTA]
    responde([plano({ id: 'p1', situacao: 'vigente', ...COMPLETO })])
    renderEm('/plano/p1')
    expect(await screen.findByText(/Para aceitar, é preciso um plano em elaboração/)).toBeTruthy()
  })
})
