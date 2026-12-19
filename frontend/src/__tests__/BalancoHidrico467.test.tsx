import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { BalancoHidrico } from '../components/prontuario/BalancoHidrico'
import { PainelHoje } from '../components/prontuario/PainelHoje'
import { BalancoHidricoConfig, medidasDasLinhas } from '../components/configuracoes/BalancoHidricoConfig'
import { deslocarDia, formatarSaldo } from '../services/balancoHidrico'
import { configuracoesApi } from '../services/configuracoes'
import { api } from '../services/api'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})
vi.mock('../services/configuracoes', () => ({ configuracoesApi: { ler: vi.fn(), salvar: vi.fn() } }))

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)
const so = (chaves: string[]) => (chave?: string) => !chave || chaves.includes(chave)
const TUDO = ['balanco_hidrico:ler', 'balanco_hidrico:registrar', 'balanco_hidrico:corrigir', 'balanco_hidrico:fechar']
const CUIDADOR = ['balanco_hidrico:ler', 'balanco_hidrico:registrar']

const REGISTRO = {
  id: 'r-1', residente_id: 'res-1', tipo: 'entrada', via: 'oral', volume_ml: 200, medida: 'Copo', sem_medida: false,
  ocorrido_em: '2026-12-18T12:00:00Z', registrado_em: '2026-12-18T12:00:00Z', autor_id: 'u-1', autor_nome: 'Ana Sintética',
}
const SEM_MEDIDA = { ...REGISTRO, id: 'r-2', tipo: 'saida', via: 'diurese', volume_ml: null, medida: null, sem_medida: true, autor_nome: 'Bia Sintética' }

function consolidado(extra: Record<string, unknown> = {}) {
  return {
    residente_id: 'res-1', dia: '2026-12-18', hora_inicio: 7,
    periodo_inicio: '2026-12-18T10:00:00Z', periodo_fim: '2026-12-19T10:00:00Z',
    aberto: true, pode_fechar: false,
    totais: { entrada_ml: 200, saida_ml: 0, saldo_ml: 200, registros: 2, saidas_sem_medida: 1 },
    por_turno: [{ chave: 'manha', entrada_ml: 200, saida_ml: 0, registros: 2 }],
    por_via: [], fechamento: null, registros: [REGISTRO, SEM_MEDIDA],
    medidas: [{ nome: 'Copo', volume_ml: 200 }, { nome: 'Xícara', volume_ml: 150 }],
    ...extra,
  }
}

function responde(dados = consolidado()) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/balanco-hidrico/residentes/res-1') return Promise.resolve({ data: dados } as any)
    if (url === '/balanco-hidrico/residentes/res-1/fechamentos') return Promise.resolve({ data: [] } as any)
    if (url === '/plantao/') return Promise.resolve({ data: [] } as any)
    throw new Error(`URL inesperada: ${url}`)
  })
}

beforeEach(() => { vi.clearAllMocks() })

describe('S6.4 (#467): cartão do balanço hídrico', () => {
  it('mostra totais, saldo com sinal, saldo parcial e turnos, sem cor de anormal', async () => {
    responde()
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    expect(await screen.findByText('+200 mL')).toBeTruthy()
    expect(screen.getByText('Saldo parcial: 1 saída sem medida.')).toBeTruthy()
    expect(screen.getByText(/Manhã: entrada 200 mL, saída 0 mL/)).toBeTruthy()
    expect(screen.getByText(/Entrada · Oral · 200 mL \(Copo\)/)).toBeTruthy()
    expect(screen.getByText(/Saída · Urina · sem medida/)).toBeTruthy()
    expect(document.querySelector('.text-critico-texto, .bg-critico-soft')).toBeNull()
    // Período em curso: não se fecha ainda.
    expect(screen.queryByRole('button', { name: /Fechar balanço/ })).toBeNull()
  })

  it('cuidador registra, mas não corrige nem fecha', async () => {
    responde(consolidado({ aberto: false, pode_fechar: true }))
    render(<BalancoHidrico residenteId="res-1" pode={so(CUIDADOR)} />)
    await screen.findByText('+200 mL')
    expect(screen.queryByRole('button', { name: /Corrigir/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Fechar balanço/ })).toBeNull()
  })

  it('registro só no período em curso; fechado não recebe registro nem correção', async () => {
    responde(consolidado({ aberto: false, pode_fechar: false, fechamento: {
      id: 'f-1', residente_id: 'res-1', periodo_inicio: '2026-12-18T10:00:00Z', periodo_fim: '2026-12-19T10:00:00Z',
      total_entrada_ml: 200, total_saida_ml: 0, saldo_ml: 200, registros: 2, saidas_sem_medida: 1,
      fechado_por: 'u-2', fechado_por_nome: 'Enf. Sintética', fechado_em: '2026-12-19T11:00:00Z',
    } }))
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    expect(await screen.findByText(/fechado por Enf. Sintética/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Registrar entrada/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Corrigir/ })).toBeNull()
    expect(screen.getByRole('button', { name: /Reabrir para corrigir/ })).toBeTruthy()
  })

  it('medida da casa vai pelo nome, sem volume (o servidor põe o configurado)', async () => {
    const user = userEvent.setup()
    responde()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<BalancoHidrico residenteId="res-1" nomeResidente="Maria Sintética" pode={so(TUDO)} />)
    await user.click(await screen.findByRole('button', { name: /Registrar entrada/ }))
    const d = within(await screen.findByRole('dialog', { name: 'Registrar líquidos' }))
    const registrar = d.getByRole('button', { name: 'Registrar' })
    expect((registrar as HTMLButtonElement).disabled).toBe(true)
    await user.click(d.getByRole('button', { name: /Copo · 200 mL/ }))
    await user.click(registrar)
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/balanco-hidrico/registros')
    const corpo = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(corpo).toMatchObject({ residente_id: 'res-1', tipo: 'entrada', via: 'oral', medida: 'Copo' })
    expect(corpo).not.toHaveProperty('volume_ml')
    expect(corpo).not.toHaveProperty('autor_id')
    expect(await screen.findByText('Entrada registrada: Copo.')).toBeTruthy()
  })

  it('saída sem medida não leva volume; "sem medida" não existe na entrada', async () => {
    const user = userEvent.setup()
    responde()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    await user.click(await screen.findByRole('button', { name: /Registrar entrada/ }))
    const d = within(await screen.findByRole('dialog', { name: 'Registrar líquidos' }))
    expect(d.queryByRole('button', { name: /Sem medida/ })).toBeNull()
    await user.click(d.getByRole('button', { name: 'Saída' }))
    await user.click(d.getByRole('button', { name: 'Fezes' }))
    await user.click(d.getByRole('button', { name: /Sem medida/ }))
    await user.click(d.getByRole('button', { name: 'Registrar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const corpo = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(corpo).toMatchObject({ tipo: 'saida', via: 'evacuacao', sem_medida: true })
    expect(corpo).not.toHaveProperty('volume_ml')
    expect(corpo).not.toHaveProperty('medida')
  })

  it('acima de 1.000 mL pede confirmação; acima de 5.000 mL recusa', async () => {
    const user = userEvent.setup()
    responde()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    await user.click(await screen.findByRole('button', { name: /Registrar entrada/ }))
    const d = within(await screen.findByRole('dialog', { name: 'Registrar líquidos' }))
    const campo = d.getByLabelText('Outro valor em mL')
    const registrar = d.getByRole('button', { name: 'Registrar' }) as HTMLButtonElement
    await user.type(campo, '6000')
    expect(d.getByRole('alert').textContent).toMatch(/1 a 5.000 mL/)
    expect(registrar.disabled).toBe(true)
    await user.clear(campo)
    await user.type(campo, '1200')
    expect(registrar.disabled).toBe(true)
    await user.click(d.getByRole('checkbox', { name: /Confirmo 1.200 mL/ }))
    await user.click(registrar)
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][1]).toMatchObject({ volume_ml: 1200 })
  })

  it('erro do servidor aparece no diálogo e o botão volta', async () => {
    const user = userEvent.setup()
    responde()
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'Este período já foi fechado' } } })
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    await user.click(await screen.findByRole('button', { name: /Registrar entrada/ }))
    const d = within(await screen.findByRole('dialog', { name: 'Registrar líquidos' }))
    await user.click(d.getByRole('button', { name: '100 mL' }))
    await user.click(d.getByRole('button', { name: 'Registrar' }))
    expect(await d.findByText(/Este período já foi fechado/)).toBeTruthy()
    expect((d.getByRole('button', { name: 'Registrar' }) as HTMLButtonElement).disabled).toBe(false)
  })

  it('corrigir exige motivo e manda o valor certo como substituto', async () => {
    const user = userEvent.setup()
    responde()
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    const botoes = await screen.findAllByRole('button', { name: /^Corrigir / })
    await user.click(botoes[0])
    const d = within(await screen.findByRole('dialog', { name: 'Corrigir registro' }))
    const salvar = d.getByRole('button', { name: 'Salvar correção' }) as HTMLButtonElement
    expect(salvar.disabled).toBe(true)
    await user.type(d.getByLabelText('Motivo da correção'), 'Era meio copo')
    await user.type(d.getByLabelText(/Valor certo em mL/), '100')
    await user.click(salvar)
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/balanco-hidrico/registros/r-1/estornar')
    expect(mockPost.mock.calls[0][1]).toMatchObject({
      motivo: 'Era meio copo', substituto: { residente_id: 'res-1', tipo: 'entrada', via: 'oral', volume_ml: 100, ocorrido_em: REGISTRO.ocorrido_em },
    })
  })

  it('fechar o período terminado manda residente e dia (quem fecha vem da sessão)', async () => {
    const user = userEvent.setup()
    responde(consolidado({ aberto: false, pode_fechar: true }))
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    await user.click(await screen.findByRole('button', { name: /Fechar balanço/ }))
    const d = within(await screen.findByRole('dialog', { name: 'Fechar balanço' }))
    expect(d.getByText(/parcial: 1 sem medida/)).toBeTruthy()
    await user.click(d.getByRole('button', { name: 'Fechar balanço' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    expect(mockPost.mock.calls[0][0]).toBe('/balanco-hidrico/fechamentos')
    expect(mockPost.mock.calls[0][1]).toEqual({ residente_id: 'res-1', dia: '2026-12-18' })
  })

  it('período anterior pede o dia anterior; o próximo fica bloqueado no período em curso', async () => {
    const user = userEvent.setup()
    responde()
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    await screen.findByText('+200 mL')
    expect((screen.getByRole('button', { name: 'Próximo período' }) as HTMLButtonElement).disabled).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Período anterior' }))
    await waitFor(() => expect(mockGet).toHaveBeenLastCalledWith('/balanco-hidrico/residentes/res-1', { params: { dia: '2026-12-17' } }))
  })

  it('a aba Hoje só mostra o cartão com balanco_hidrico:ler', async () => {
    responde()
    const { unmount } = render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler'])} /></MemoryRouter>)
    await waitFor(() => expect(mockGet).toHaveBeenCalled())
    expect(screen.queryByRole('heading', { name: /Balanço hídrico/ })).toBeNull()
    unmount()
    render(<MemoryRouter><PainelHoje residenteId="res-1" pode={so(['plantao:ler', 'balanco_hidrico:ler'])} /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: /Balanço hídrico/ })).toBeTruthy()
  })

  it('resposta fora do contrato mostra o erro do cartão, sem quebrar a tela', async () => {
    mockGet.mockResolvedValue({ data: [] } as any)
    render(<BalancoHidrico residenteId="res-1" pode={so(TUDO)} />)
    expect(await screen.findByText('Não foi possível carregar o balanço')).toBeTruthy()
  })

  it('utilitários: saldo com sinal e troca de dia sem fuso', () => {
    expect(formatarSaldo(-150)).toBe('−150 mL')
    expect(formatarSaldo(0)).toBe('0 mL')
    expect(deslocarDia('2026-03-01', -1)).toBe('2026-02-28')
    expect(medidasDasLinhas([{ nome: ' Copo ', ml: '200' }, { nome: '', ml: '' }])).toEqual([{ nome: 'Copo', volume_ml: 200 }])
  })
})

describe('S6.4 (#467): Configurações do balanço', () => {
  it('salva a hora de início e as medidas da casa', async () => {
    const user = userEvent.setup()
    const dados = { id: 'i', razao_social: 'Casa Sintética', balanco_hidrico_hora_inicio: null, balanco_hidrico_medidas: null } as any
    vi.mocked(configuracoesApi.salvar).mockResolvedValue({ ...dados, balanco_hidrico_hora_inicio: 6, balanco_hidrico_medidas: [{ nome: 'Copo', volume_ml: 200 }] })
    const aoSalvar = vi.fn()
    render(<BalancoHidricoConfig dados={dados} editavel aoSalvar={aoSalvar} />)
    expect((screen.getByLabelText('Início do período') as HTMLSelectElement).value).toBe('7')
    await user.selectOptions(screen.getByLabelText('Início do período'), '6')
    await user.click(screen.getByRole('button', { name: /Adicionar medida/ }))
    await user.type(screen.getByLabelText('Nome'), 'Copo')
    await user.type(screen.getByLabelText('mL'), '200')
    await user.click(screen.getByRole('button', { name: 'Salvar balanço hídrico' }))
    await waitFor(() => expect(configuracoesApi.salvar).toHaveBeenCalledWith({
      balanco_hidrico_hora_inicio: 6, balanco_hidrico_medidas: [{ nome: 'Copo', volume_ml: 200 }],
    }))
    expect(aoSalvar).toHaveBeenCalled()
    expect(await screen.findByText('Balanço hídrico salvo.')).toBeTruthy()
  })

  it('medida sem volume não é enviada', async () => {
    const user = userEvent.setup()
    render(<BalancoHidricoConfig dados={{ id: 'i' } as any} editavel aoSalvar={vi.fn()} />)
    await user.click(screen.getByRole('button', { name: /Adicionar medida/ }))
    await user.type(screen.getByLabelText('Nome'), 'Caneca')
    await user.click(screen.getByRole('button', { name: 'Salvar balanço hídrico' }))
    expect(await screen.findByText(/precisa de nome e de 1 a 5.000 mL/)).toBeTruthy()
    expect(configuracoesApi.salvar).not.toHaveBeenCalled()
  })
})
