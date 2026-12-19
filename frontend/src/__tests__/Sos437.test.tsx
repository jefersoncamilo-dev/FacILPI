import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { DosesDoDia } from '../components/medicacao/DosesDoDia'
import { SeNecessarioDaIlpi } from '../components/medicacao/SeNecessario'
import { CorrigirUmaDose } from '../components/plantao/CorrigirDoses'
import { instanteDoSos } from '../components/plantao/RegistrarDose'
import { resumoDoSos, situacaoDaDose } from '../lib/doses'
import { formatarHoraDoItem, paraCampoDataHora } from '../lib/tempo'
import { api } from '../services/api'
import type { Prescricao } from '../services/medicacao'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})

const mockGet = vi.mocked(api.get)
const mockPost = vi.mocked(api.post)

const so = (chaves: string[]) => (chave?: string) => !chave || chaves.includes(chave)
const TODAS = so(['administracoes:ler', 'administracoes:criar', 'administracoes:corrigir', 'prescricoes:ler', 'doses_previstas:ler'])
const ha = (min: number) => new Date(Date.now() - min * 60_000).toISOString()
const daqui = (min: number) => new Date(Date.now() + min * 60_000).toISOString()

const ULTIMA = ha(60)
const SOS: Prescricao = {
  id: 'p-sos', residente_id: 'res-1', medicamento_id: 'm1', prescritor: 'u1', dose: '1', unidade: 'cp', via: 'oral',
  inicio: '2026-12-01', situacao: 'ativa', medicamento_snapshot: { nome: 'Dipirona' },
  tipo_posologia: 'se_necessario', sos_indicacao: 'Dor', sos_intervalo_minimo_min: 360, sos_max_doses_24h: 4,
  sos_resumo: { ultimo_registro_em: ULTIMA, ultimo_resultado: 'administrada', ultima_administrada_em: ULTIMA,
    pode_a_partir_de: daqui(300), administradas_24h: 1 },
}
const FIXA: Prescricao = { ...SOS, id: 'p-fixa', tipo_posologia: 'horarios_fixos', sos_resumo: null, medicamento_snapshot: { nome: 'Losartana' } }
const DOSE_SOS = { id: 'd-sos', residente_id: 'res-1', prescricao_id: 'p-sos', previsto_em: ULTIMA, situacao: 'prevista',
  pendente: false, origem: 'sob_demanda', motivo_sob_demanda: 'Queixa de dor' }
const REGISTRO_SOS = { id: 'a1', residente_id: 'res-1', dose_prevista_id: 'd-sos', resultado: 'administrada', ocorrido_em: ULTIMA,
  executor_nome: 'Ana Enfermeira', origem: 'sob_demanda', motivo_sob_demanda: 'Queixa de dor', quantidade_realizada: 1 }

function responde({ doses = [DOSE_SOS], registros = [REGISTRO_SOS], prescricoes = [SOS, FIXA] }: {
  doses?: unknown[]; registros?: unknown[]; prescricoes?: unknown[]
} = {}) {
  mockGet.mockImplementation(((url: string) => {
    if (url === '/doses-previstas/') return Promise.resolve({ data: doses })
    if (url === '/administracoes/') return Promise.resolve({ data: registros })
    if (url === '/prescricoes/') return Promise.resolve({ data: prescricoes })
    throw new Error(`URL inesperada: ${url}`)
  }) as any)
}

function cartao(pode = TODAS) {
  return render(<DosesDoDia residenteId="res-1" nomeResidente="Maria Sintética" pode={pode}
    prescricoes={{ [SOS.id]: SOS, [FIXA.id]: FIXA }} nomeDoMedicamento={p => p.medicamento_snapshot?.nome || 'Medicamento'} />)
}

beforeEach(() => { vi.clearAllMocks() })

describe('#437 — regras do SOS no cartão de doses', () => {
  it('"pode a partir de" só no futuro; contador com o máximo', () => {
    expect(resumoDoSos(SOS)).toEqual({ podeAPartirDe: formatarHoraDoItem(SOS.sos_resumo!.pode_a_partir_de), contador: '1 de 4 nas últimas 24 h', noMaximo: false })
    const passou = resumoDoSos({ ...SOS, sos_resumo: { ...SOS.sos_resumo!, pode_a_partir_de: ha(5), administradas_24h: 4 } })
    expect(passou).toEqual({ podeAPartirDe: null, contador: '4 de 4 nas últimas 24 h', noMaximo: true })
    expect(resumoDoSos({ sos_max_doses_24h: 4, sos_resumo: null }).contador).toBe('0 de 4 nas últimas 24 h')
  })

  it('"Quando" editado: no minuto corrente vale agora (com segundos); minuto anterior vale o escolhido', () => {
    const agora = new Date('2026-12-17T15:30:42Z')
    expect(instanteDoSos(paraCampoDataHora(agora), true, agora)).toBe(agora)
    const antes = instanteDoSos(paraCampoDataHora(new Date(agora.getTime() - 20 * 60_000)), true, agora)
    expect(agora.getTime() - antes.getTime()).toBe(20 * 60_000 + 42_000)
  })

  it('dose SOS sem registro nunca é "Atrasada" nem registrável pela lista', () => {
    const s = situacaoDaDose({ previsto_em: ha(120), situacao: 'prevista', pendente: true, origem: 'sob_demanda' }, undefined)
    expect(s).toMatchObject({ texto: 'Sem registro', registravel: false })
    expect(situacaoDaDose({ previsto_em: ha(120), situacao: 'prevista', pendente: true }, undefined).texto).toBe('Atrasada')
  })
})

describe('#437 — seção "Se necessário" no cartão de doses (Medicação e prontuário)', () => {
  it('mostra indicação, último registro com quem, "pode a partir de" e o contador; só o SOS ativo', async () => {
    responde()
    cartao()
    const secao = within(await screen.findByRole('region', { name: 'Se necessário' }))
    expect(secao.getByText('Se necessário (1)')).toBeTruthy()
    expect(secao.getByText('Dipirona — 1 cp · oral')).toBeTruthy()
    expect(secao.getByText('Indicação: Dor')).toBeTruthy()
    expect(await secao.findByText(`Último registro: dada ${formatarHoraDoItem(ULTIMA)} por Ana Enfermeira`)).toBeTruthy()
    expect(secao.getByText(`Pode a partir de ${formatarHoraDoItem(SOS.sos_resumo!.pode_a_partir_de)}`)).toBeTruthy()
    expect(secao.getByText('1 de 4 nas últimas 24 h')).toBeTruthy()
    expect(secao.queryByText(/Losartana/)).toBeNull()
  })

  it('a dose SOS registrada entra na lista com a etiqueta "Se necessário", nunca "Atrasada"', async () => {
    responde()
    cartao()
    const item = (await screen.findByText('Dipirona 1 cp')).closest('li')!
    expect(within(item).getByText('Se necessário')).toBeTruthy()
    expect(within(item).getByText(`Feita ${formatarHoraDoItem(ULTIMA)} por Ana Enfermeira`)).toBeTruthy()
    expect(within(item).queryByText('Atrasada')).toBeNull()
    expect(within(item).queryByRole('button', { name: /Registrar/ })).toBeNull()
    expect(within(item).getByRole('button', { name: /Corrigir/ })).toBeTruthy()
  })

  it('sem dose do dia, a seção aparece mesmo assim', async () => {
    responde({ doses: [], registros: [] })
    cartao()
    expect(await screen.findByText('Nenhuma dose prevista para hoje.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Dar agora Dipirona' })).toBeTruthy()
    expect(screen.getByText('Último registro: dada ' + formatarHoraDoItem(ULTIMA))).toBeTruthy()
  })

  it('sem administracoes:criar, mostra o SOS sem o "Dar agora"', async () => {
    responde()
    cartao(so(['administracoes:ler', 'doses_previstas:ler']))
    expect(await screen.findByText('Indicação: Dor')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Dar agora/ })).toBeNull()
  })

  it('"Dar agora": motivo obrigatório, divergência do servidor pede justificativa e grava no endpoint do SOS', async () => {
    const user = userEvent.setup()
    responde({ doses: [], registros: [] })
    cartao()
    await user.click(await screen.findByRole('button', { name: 'Dar agora Dipirona' }))
    const dialogo = within(await screen.findByRole('dialog', { name: 'Registrar dose se necessário' }))
    expect(dialogo.getByText('Maria Sintética')).toBeTruthy()
    expect(dialogo.getByText('Dor')).toBeTruthy()
    // D13: no SOS só dar ou recusar.
    expect(dialogo.queryByRole('option', { name: 'Omitida' })).toBeNull()
    expect((dialogo.getByLabelText('Quantidade administrada') as HTMLInputElement).value).toBe('1')

    await user.click(dialogo.getByRole('button', { name: 'Confirmar' }))
    expect(dialogo.getByRole('alert').textContent).toMatch(/Informe o motivo/)
    expect(mockPost).not.toHaveBeenCalled()

    await user.type(dialogo.getByLabelText('Motivo: por que agora (obrigatório)'), 'Queixa de dor no joelho')
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: 'REGISTRO_DIVERGENTE', divergencias: [
      { chave: 'intervalo_minimo', texto: 'Antes do intervalo mínimo de 6 h desde a última dose dada.' }] } } } })
    await user.click(dialogo.getByRole('button', { name: 'Confirmar' }))
    const aviso = within(await dialogo.findByRole('alert', { name: 'Confira antes de registrar' }))
    expect(aviso.getByText('Antes do intervalo mínimo de 6 h desde a última dose dada.')).toBeTruthy()
    const registrar = dialogo.getByRole('button', { name: 'Registrar mesmo assim' }) as HTMLButtonElement
    expect(registrar.disabled).toBe(true)

    await user.type(aviso.getByLabelText('Justificativa (obrigatória)'), 'Dor intensa, médico avisado')
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    await user.click(registrar)
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(2))
    const [url, corpo] = mockPost.mock.calls[1] as [string, Record<string, unknown>]
    expect(url).toBe('/administracoes/sob-demanda')
    expect(corpo).toMatchObject({ prescricao_id: 'p-sos', resultado: 'administrada', motivo: 'Queixa de dor no joelho',
      quantidade_realizada: 1, justificativa_divergencia: 'Dor intensa, médico avisado' })
    expect(corpo).not.toHaveProperty('dose_prevista_id')
    expect(Math.abs(new Date(corpo.ocorrido_em as string).getTime() - Date.now())).toBeLessThan(2 * 60_000)
    expect(await screen.findByText('Dose registrada como dada.')).toBeTruthy()
  })

  it('recusa no SOS pede justificativa e não manda quantidade', async () => {
    const user = userEvent.setup()
    responde({ doses: [], registros: [] })
    cartao()
    await user.click(await screen.findByRole('button', { name: 'Dar agora Dipirona' }))
    const dialogo = within(await screen.findByRole('dialog', { name: 'Registrar dose se necessário' }))
    await user.type(dialogo.getByLabelText('Motivo: por que agora (obrigatório)'), 'Queixa de dor')
    await user.selectOptions(dialogo.getByLabelText('Resultado'), 'recusada')
    await user.type(dialogo.getByPlaceholderText('Justificativa (obrigatória)'), 'Residente não quis')
    mockPost.mockResolvedValueOnce({ data: {} } as any)
    await user.click(dialogo.getByRole('button', { name: 'Confirmar' }))
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1))
    const corpo = mockPost.mock.calls[0][1] as Record<string, unknown>
    expect(corpo).toMatchObject({ resultado: 'recusada', justificativa: 'Residente não quis', motivo: 'Queixa de dor' })
    expect(corpo).not.toHaveProperty('quantidade_realizada')
    expect(await screen.findByText('Recusa registrada.')).toBeTruthy()
  })
})

describe('#437 — "Se necessário" no Meu Plantão (SOS da ILPI)', () => {
  const OUTRO: Prescricao = { ...SOS, id: 'p-sos-2', residente_id: 'res-2', medicamento_snapshot: { nome: 'Paracetamol' }, sos_resumo: { administradas_24h: 0 } }
  const nomes = { 'res-1': 'Maria Sintética', 'res-2': 'João Sintético' }

  it('pede só o SOS ativo e mostra de quem é; segue o filtro de residente', async () => {
    responde({ prescricoes: [SOS, OUTRO], registros: [REGISTRO_SOS] })
    const { rerender } = render(<SeNecessarioDaIlpi nomes={nomes} pode={TODAS} />)
    expect(await screen.findByText('Se necessário (2)')).toBeTruthy()
    const chamada = mockGet.mock.calls.find(c => c[0] === '/prescricoes/')!
    expect((chamada[1] as any).params).toMatchObject({ situacao: 'ativa', tipo_posologia: 'se_necessario' })
    expect(screen.getByText('João Sintético')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Dar agora Dipirona para Maria Sintética' })).toBeTruthy()
    expect(screen.getByText('Nenhum registro ainda.')).toBeTruthy()
    expect(await screen.findByText(`Último registro: dada ${formatarHoraDoItem(ULTIMA)} por Ana Enfermeira`)).toBeTruthy()

    rerender(<SeNecessarioDaIlpi nomes={nomes} residenteId="res-2" pode={TODAS} />)
    expect(screen.getByText('Se necessário (1)')).toBeTruthy()
    expect(screen.queryByText('Maria Sintética')).toBeNull()
  })

  it('sem administracoes:criar (ex.: cuidador) não aparece nem consulta', () => {
    responde()
    const { container } = render(<SeNecessarioDaIlpi nomes={nomes} pode={so(['prescricoes:ler', 'administracoes:ler'])} />)
    expect(container.textContent).toBe('')
    expect(mockGet).not.toHaveBeenCalled()
  })
})

describe('#437 — corrigir uma dose SOS', () => {
  it('não oferece "Não administrada" e avisa que anular cancela a dose', async () => {
    const user = userEvent.setup()
    render(<CorrigirUmaDose registro={{ ...REGISTRO_SOS, resultado: 'administrada', previsto_em: ULTIMA } as any}
      nome="Maria Sintética" onFechar={() => {}} onCorrigido={() => {}} />)
    const grupo = within(await screen.findByRole('group', { name: 'Como deve ficar' }))
    expect(grupo.queryByRole('button', { name: 'Não administrada' })).toBeNull()
    expect(grupo.getByRole('button', { name: 'Recusada' })).toBeTruthy()
    await user.click(grupo.getByRole('button', { name: 'Anular registro' }))
    expect(screen.getByText('O registro fica no histórico como anulado e a dose se necessário é cancelada.')).toBeTruthy()
  })
})
