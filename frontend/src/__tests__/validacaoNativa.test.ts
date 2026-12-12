import { afterEach, describe, expect, it } from 'vitest'
import { instalarValidacaoEmPortugues, mensagemEmPortugues } from '../lib/validacaoNativa'

describe('E3.4 (D48): validação do navegador em português', () => {
  let desinstalar = () => {}
  afterEach(() => { desinstalar(); document.body.innerHTML = '' })

  function campo(html: string) {
    document.body.innerHTML = `<form>${html}</form>`
    return document.querySelector('input, select, textarea') as HTMLInputElement
  }

  it('data antes do mínimo diz a data em dd/mm/aaaa, não "Value must be"', () => {
    desinstalar = instalarValidacaoEmPortugues()
    const el = campo('<input type="date" min="2026-11-12" value="2026-11-10" />')
    expect(el.checkValidity()).toBe(false)
    expect(el.validationMessage).toBe('A data deve ser 12/11/2026 ou depois.')
    // Ao corrigir, volta a valer só a regra do campo.
    el.value = '2026-11-13'
    el.dispatchEvent(new Event('input', { bubbles: true }))
    expect(el.checkValidity()).toBe(true)
  })

  it('obrigatório, número e padrão', () => {
    expect(mensagemEmPortugues(campo('<input required value="" />'))).toBe('Preencha este campo.')
    expect(mensagemEmPortugues(campo('<input type="number" max="10" value="11" />'))).toBe('O valor deve ser 10 ou menos.')
    expect(mensagemEmPortugues(campo('<input pattern="\\d{2}:\\d{2}" title="Use HH:MM (ex.: 08:00)." value="8h" />'))).toBe('Use HH:MM (ex.: 08:00).')
  })

  it('mensagem própria do formulário não é trocada', () => {
    desinstalar = instalarValidacaoEmPortugues()
    const el = campo('<input required value="" />')
    el.setCustomValidity('Escolha o residente.')
    el.checkValidity()
    expect(el.validationMessage).toBe('Escolha o residente.')
  })
})
