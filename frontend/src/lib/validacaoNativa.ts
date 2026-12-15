/**
 * E3.4 (D48): a validação nativa do navegador fala a língua do navegador
 * ("Value must be 12/11/2026 or later"). Aqui ela passa a falar português, em
 * todos os campos, sem mexer em cada formulário: no evento `invalid` a mensagem
 * vira a nossa; ao digitar, volta a valer só a regra do campo.
 */
type Campo = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement

const dataBr = (iso: string) => {
  const [a, m, d] = iso.slice(0, 10).split('-')
  return d && m && a ? `${d}/${m}/${a}` : iso
}

function limite(campo: Campo, valor: string): string {
  const tipo = (campo as HTMLInputElement).type
  if (tipo === 'date') return dataBr(valor)
  if (tipo === 'datetime-local') return `${dataBr(valor)} ${valor.slice(11, 16)}`
  return valor.replace('.', ',')
}

export function mensagemEmPortugues(campo: Campo): string {
  const v = campo.validity
  const input = campo as HTMLInputElement
  const tipo = input.type
  const ehData = tipo === 'date' || tipo === 'datetime-local' || tipo === 'time'
  if (v.valueMissing) return campo instanceof HTMLSelectElement ? 'Escolha uma opção.' : 'Preencha este campo.'
  if (v.badInput) return ehData ? 'Data ou hora incompleta. Confira o que foi digitado.' : 'Informe um número válido.'
  if (v.rangeUnderflow) return ehData ? `A data deve ser ${limite(campo, input.min)} ou depois.` : `O valor deve ser ${limite(campo, input.min)} ou mais.`
  if (v.rangeOverflow) return ehData ? `A data deve ser ${limite(campo, input.max)} ou antes.` : `O valor deve ser ${limite(campo, input.max)} ou menos.`
  if (v.typeMismatch) return tipo === 'email' ? 'Informe um e-mail válido (ex.: nome@dominio.com).' : 'Formato inválido. Confira o que foi digitado.'
  if (v.patternMismatch) return campo.title || 'Formato inválido. Confira o que foi digitado.'
  if (v.tooShort) return `Use pelo menos ${input.minLength} caracteres.`
  if (v.tooLong) return `Use no máximo ${input.maxLength} caracteres.`
  if (v.stepMismatch) return ehData ? 'Horário fora do intervalo permitido.' : 'Valor fora do intervalo permitido.'
  return ''
}

const ehCampo = (alvo: EventTarget | null): alvo is Campo =>
  alvo instanceof HTMLInputElement || alvo instanceof HTMLSelectElement || alvo instanceof HTMLTextAreaElement

export function instalarValidacaoEmPortugues(raiz: Document = document): () => void {
  const aoInvalidar = (e: Event) => {
    if (!ehCampo(e.target)) return
    const campo = e.target
    // Só mensagens nossas são trocadas; uma mensagem própria do formulário fica.
    if (campo.validity.customError && !campo.dataset.validacaoPt) return
    campo.setCustomValidity('')
    const msg = mensagemEmPortugues(campo)
    if (msg) {
      campo.dataset.validacaoPt = '1'
      campo.setCustomValidity(msg)
    }
  }
  const aoMudar = (e: Event) => {
    if (!ehCampo(e.target) || !e.target.dataset.validacaoPt) return
    delete e.target.dataset.validacaoPt
    e.target.setCustomValidity('')
  }
  raiz.addEventListener('invalid', aoInvalidar, true)
  raiz.addEventListener('input', aoMudar, true)
  raiz.addEventListener('change', aoMudar, true)
  return () => {
    raiz.removeEventListener('invalid', aoInvalidar, true)
    raiz.removeEventListener('input', aoMudar, true)
    raiz.removeEventListener('change', aoMudar, true)
  }
}
