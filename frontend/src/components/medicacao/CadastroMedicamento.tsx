import { useState, type FormEvent } from 'react'
import { Plus } from 'lucide-react'
import { mensagemDeErro } from '../../services/api'
import { criarMedicamento, type Medicamento } from '../../services/medicacao'
import { Button } from '../ui/button'
import { Input, Label } from '../ui/input'
import { Alert } from '../ui/feedback'

const VAZIO = { nome: '', concentracao: '', principio_ativo: '' }

/**
 * #462: cadastro no catálogo de medicamentos da ILPI, fora da prescrição. Quem
 * cadastra é quem tem `medicamentos:criar` (Enfermagem, RT e Gestor); quem
 * prescreve é só o Médico (E2.1). O catálogo é da instituição, não do residente.
 *
 * E3.6: nome + concentração repetidos voltam 409 do backend, mostrado como veio
 * ("'Metformina 500 mg' já está no catálogo..."). O backend é a autoridade.
 */
export function CadastroMedicamento({ aoCadastrar }: { aoCadastrar: (m: Medicamento) => void }) {
  const [aberto, setAberto] = useState(false)
  const [form, setForm] = useState(VAZIO)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')
  const [sucesso, setSucesso] = useState('')
  const set = (k: keyof typeof VAZIO) => (e: { target: { value: string } }) => setForm(f => ({ ...f, [k]: e.target.value }))

  function fechar() {
    setForm(VAZIO)
    setErro('')
    setAberto(false)
  }

  async function enviar(e: FormEvent) {
    e.preventDefault()
    if (!form.nome.trim() || enviando) return
    setEnviando(true)
    try {
      const m = await criarMedicamento(form)
      aoCadastrar(m)
      setSucesso(`${[m.nome, m.concentracao].filter(Boolean).join(' ')} cadastrado no catálogo.`)
      fechar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível cadastrar o medicamento.'))
    } finally {
      setEnviando(false)
    }
  }

  return (
    <section aria-label="Catálogo de medicamentos" className="space-y-2">
      {sucesso && <Alert variant="success">{sucesso}</Alert>}
      {!aberto ? (
        <Button variant="outline" onClick={() => { setSucesso(''); setAberto(true) }}>
          <Plus aria-hidden className="size-4" /> Cadastrar medicamento
        </Button>
      ) : (
        <form onSubmit={enviar} aria-label="Cadastrar medicamento" className="glass-strong space-y-4 rounded-card p-4">
          <div>
            <h2 className="font-display text-titulo-secao text-brand-ink">Cadastrar medicamento no catálogo</h2>
            <p className="text-sm text-textMuted">
              O catálogo é da instituição: o medicamento passa a aparecer na prescrição de todos os residentes.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <Label htmlFor="cm-nome">Nome</Label>
              <Input id="cm-nome" required maxLength={255} placeholder="ex.: Metformina" value={form.nome} onChange={set('nome')} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="cm-concentracao">Concentração</Label>
              <Input id="cm-concentracao" maxLength={100} placeholder="ex.: 500 mg" value={form.concentracao} onChange={set('concentracao')} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="cm-principio">Princípio ativo</Label>
              <Input id="cm-principio" maxLength={255} placeholder="ex.: metformina" value={form.principio_ativo} onChange={set('principio_ativo')} />
            </div>
          </div>
          {form.nome.trim() && !form.principio_ativo.trim() && (
            <p className="text-sm text-alerta">
              Sem princípio ativo, a conferência de alergia e duplicidade usa só o nome do medicamento.
            </p>
          )}
          {erro && <Alert variant="error">{erro}</Alert>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={!form.nome.trim() || enviando}>Cadastrar</Button>
            <Button type="button" variant="outline" onClick={fechar}>Cancelar</Button>
          </div>
        </form>
      )}
    </section>
  )
}
