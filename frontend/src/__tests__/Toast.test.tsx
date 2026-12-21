import { beforeAll, describe, it, expect } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ToastProvider, useToast, type ToastOpcoes } from '../components/ui/toast'

function Disparador({ opcoes, rotulo = 'Salvar' }: { opcoes: ToastOpcoes; rotulo?: string }) {
  const { toast } = useToast()
  return <button type="button" onClick={() => toast(opcoes)}>{rotulo}</button>
}

describe('Toast (E3.1)', () => {
  // O jsdom não tem captura de ponteiro; o Radix Toast a usa no gesto de deslizar.
  beforeAll(() => {
    const proto = Element.prototype as unknown as Record<string, unknown>
    proto.hasPointerCapture ??= () => false
    proto.setPointerCapture ??= () => {}
    proto.releasePointerCapture ??= () => {}
  })

  it('mostra o aviso de sucesso com título, descrição e ícone, sem roubar o foco', async () => {
    render(<ToastProvider><Disparador opcoes={{ title: 'Agendamento salvo.', description: 'Já está na lista.' }} /></ToastProvider>)
    const botao = screen.getByRole('button', { name: 'Salvar' })
    await userEvent.click(botao)

    const aviso = (await screen.findAllByText('Agendamento salvo.')).map(el => el.closest('li')).find(Boolean)!
    expect(aviso).toBeTruthy()
    expect(aviso.getAttribute('data-variant')).toBe('success')
    expect(aviso.textContent).toContain('Já está na lista.')
    expect(aviso.querySelector('svg[aria-hidden="true"]')).toBeTruthy()
    // Quem disparou continua com o foco: o aviso não interrompe o trabalho.
    expect(document.activeElement).toBe(botao)
  })

  it('anuncia ao leitor de tela por uma região aria-live, educada no sucesso', async () => {
    render(<ToastProvider><Disparador opcoes={{ title: 'Agendamento salvo.' }} /></ToastProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => {
      const anuncio = Array.from(document.querySelectorAll('[aria-live]'))
        .find(el => el.textContent?.includes('Agendamento salvo.') && el.getAttribute('aria-live') !== 'off')
      expect(anuncio?.getAttribute('aria-live')).toBe('polite')
      expect(anuncio?.getAttribute('role')).toBe('status')
    })
    // A lista de avisos é uma região rotulada em português, alcançável por F8.
    expect(screen.getByRole('region', { name: /Avisos/ })).toBeTruthy()
  })

  it('erro é anunciado na hora (assertive) e tem estilo próprio', async () => {
    render(<ToastProvider><Disparador opcoes={{ title: 'Não foi possível salvar.', variant: 'error' }} /></ToastProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    const aviso = (await screen.findAllByText('Não foi possível salvar.')).map(el => el.closest('li')).find(Boolean)!
    expect(aviso.getAttribute('data-variant')).toBe('error')
    await waitFor(() => {
      const anuncio = Array.from(document.querySelectorAll('[aria-live="assertive"]'))
        .find(el => el.textContent?.includes('Não foi possível salvar.'))
      expect(anuncio).toBeTruthy()
    })
  })

  it('fecha pelo botão "Fechar aviso"', async () => {
    render(<ToastProvider><Disparador opcoes={{ title: 'Agendamento salvo.' }} /></ToastProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Fechar aviso' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Fechar aviso' })).toBeNull())
  })

  it('some sozinho depois da duração', async () => {
    render(<ToastProvider><Disparador opcoes={{ title: 'Rápido.', duration: 800 }} /></ToastProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByRole('button', { name: 'Fechar aviso' })).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Fechar aviso' })).toBeNull(), { timeout: 2000 })
  })

  it('mostra no máximo três avisos ao mesmo tempo', async () => {
    let n = 0
    function Varios() {
      const { sucesso } = useToast()
      return <button type="button" onClick={() => sucesso(`Aviso ${++n}`)}>Mais</button>
    }
    render(<ToastProvider><Varios /></ToastProvider>)
    for (let i = 0; i < 4; i++) await userEvent.click(screen.getByRole('button', { name: 'Mais' }))
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Fechar aviso' })).toHaveLength(3))
    expect(screen.queryByText('Aviso 1')).toBeNull()
  })

  it('sem o provider, o hook não quebra a tela', async () => {
    render(<Disparador opcoes={{ title: 'Sem provider.' }} />)
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    expect(screen.queryByText('Sem provider.')).toBeNull()
  })
})
