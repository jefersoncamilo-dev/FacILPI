import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { Configuracoes } from '../pages/Configuracoes'
import { configuracoesApi } from '../services/configuracoes'

vi.mock('../services/configuracoes', () => ({ configuracoesApi: { ler: vi.fn(), salvar: vi.fn() } }))
const BASE = { id: 'i', razao_social: 'Casa Sintética', cnpj: null, situacao: 'ATIVA', telefone: '11', fuso_horario: 'America/Sao_Paulo' } as any

describe('Configuracoes', () => {
  beforeEach(() => vi.clearAllMocks())

  it('carrega e salva sem enviar razão social', async () => {
    vi.mocked(configuracoesApi.ler).mockResolvedValue(BASE)
    vi.mocked(configuracoesApi.salvar).mockResolvedValue(BASE)
    render(<MemoryRouter><Configuracoes /></MemoryRouter>)
    expect(await screen.findByText(/Casa Sintética/)).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(configuracoesApi.salvar).toHaveBeenCalled())
    expect(vi.mocked(configuracoesApi.salvar).mock.calls[0][0]).not.toHaveProperty('razao_social')
  })

  it('E1.6: salva as faixas de sinais vitais só com os campos preenchidos', async () => {
    const salvo = { ...BASE, limites_sinais_vitais: { temperatura: { alerta_acima_de: 37.8 }, pa_invertida: 'bloquear' } }
    vi.mocked(configuracoesApi.ler).mockResolvedValue({ ...BASE, limites_sinais_vitais: null })
    vi.mocked(configuracoesApi.salvar).mockResolvedValue(salvo)
    render(<MemoryRouter><Configuracoes /></MemoryRouter>)
    await userEvent.type(await screen.findByLabelText('Alertar acima de', { selector: '#faixa-temperatura-alerta_acima_de' }), '37,8')
    await userEvent.selectOptions(screen.getByLabelText(/sistólica menor ou igual/), 'bloquear')
    await userEvent.click(screen.getByRole('button', { name: 'Salvar faixas' }))
    await waitFor(() => expect(configuracoesApi.salvar).toHaveBeenCalledWith({
      limites_sinais_vitais: { temperatura: { alerta_acima_de: 37.8 }, pa_invertida: 'bloquear' } }))
    expect(await screen.findByText('Faixas de sinais vitais salvas.')).toBeTruthy()
  })

  it('E1.6: número inválido na faixa não é enviado', async () => {
    vi.mocked(configuracoesApi.ler).mockResolvedValue({ ...BASE, limites_sinais_vitais: null })
    render(<MemoryRouter><Configuracoes /></MemoryRouter>)
    await userEvent.type(await screen.findByLabelText('Mínimo possível', { selector: '#faixa-saturacao-minimo_possivel' }), 'abc')
    await userEvent.click(screen.getByRole('button', { name: 'Salvar faixas' }))
    expect(await screen.findByText('Saturação: "Mínimo possível" deve ser um número.')).toBeTruthy()
    expect(configuracoesApi.salvar).not.toHaveBeenCalled()
  })

  it('403 mostra sem acesso', async () => {
    vi.mocked(configuracoesApi.ler).mockRejectedValue({ response: { status: 403 } })
    render(<MemoryRouter><Configuracoes /></MemoryRouter>)
    expect(await screen.findByText('Seu perfil não acessa as configurações. Fale com a coordenação.')).toBeTruthy()
  })
})
