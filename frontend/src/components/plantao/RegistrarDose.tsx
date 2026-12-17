import { useEffect, useState } from 'react'
import { mensagemDeErro } from '../../services/api'
import { Modal } from '../Modal'
import {
  divergenciasPendentes, quantidadePrescrita, registrarAdministracao, rotuloDoItem,
  type Divergencia, type PlantaoItem, type ResultadoDose,
} from '../../services/plantao'
import { formatarHoraDoItem } from '../../lib/tempo'

/** O que o cartão da dose precisa (o item do plantão ou a dose do dia na Medicação). */
export type DoseParaRegistrar = Pick<PlantaoItem, 'origem' | 'registro_id' | 'residente_id' | 'previsto_em' | 'descricao' | 'medicacao'>

interface Form {
  resultadoDose: ResultadoDose
  quantidade: string
  justificativa: string
  observacao: string
  /** E1.3 (#372): justificativa pedida pela API quando há divergência. */
  justificativaDivergencia: string
}

/**
 * Pós-QA E5.8: registrar (dar, recusar, não dar) uma dose. É o mesmo diálogo no
 * Meu Plantão e na Medicação do residente: mesma API, mesmas validações e o
 * mesmo aviso de divergência (E1.3). O instante é o de agora.
 */
export function RegistrarDose({ item, nomeResidente, onFechar, onSalvo, onFalha }: {
  item: DoseParaRegistrar | null
  nomeResidente?: string
  onFechar: () => void
  /** `resultado`: o que foi gravado, para a mensagem dizer "Recusa registrada" e não "Administração". */
  onSalvo: (item: DoseParaRegistrar, resultado: ResultadoDose) => void
  /** Falha que não é divergência (ex.: outro plantonista já registrou): quem abriu recarrega. */
  onFalha?: () => void
}) {
  const [form, setForm] = useState<Form>({ resultadoDose: 'administrada', quantidade: '', justificativa: '', observacao: '', justificativaDivergencia: '' })
  const [divergencias, setDivergencias] = useState<Divergencia[] | null>(null)
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    if (!item) return
    // E1.3 (#372): a quantidade já vem com a dose prescrita.
    setForm({ resultadoDose: 'administrada', quantidade: quantidadePrescrita(item.medicacao?.dose), justificativa: '', observacao: '', justificativaDivergencia: '' })
    setDivergencias(null)
    setErro('')
  }, [item])

  // Espelha as validações condicionais do backend para não gastar uma ida com um 422 previsível.
  function validar(): string {
    if (form.resultadoDose === 'administrada') {
      const quantidade = Number(form.quantidade)
      if (!form.quantidade.trim() || Number.isNaN(quantidade) || quantidade <= 0) return 'Informe a quantidade realizada (maior que zero).'
    } else if (!form.justificativa.trim()) {
      return 'Justificativa obrigatória para recusa ou omissão.'
    }
    return ''
  }

  async function confirmar() {
    if (!item) return
    const invalido = validar()
    if (invalido) { setErro(invalido); return }
    setSalvando(true)
    setErro('')
    try {
      await registrarAdministracao({
        dose_prevista_id: item.registro_id,
        resultado: form.resultadoDose,
        ocorrido_em: new Date().toISOString(),
        ...(form.resultadoDose === 'administrada' ? { quantidade_realizada: Number(form.quantidade) } : {}),
        ...(form.justificativa.trim() ? { justificativa: form.justificativa.trim() } : {}),
        ...(form.observacao.trim() ? { observacao: form.observacao.trim() } : {}),
        ...(divergencias && form.justificativaDivergencia.trim()
          ? { justificativa_divergencia: form.justificativaDivergencia.trim() } : {}),
      })
      onSalvo(item, form.resultadoDose)
    } catch (e) {
      // E1.3 (#372): divergência (quantidade, fora da janela) — mostra o que diverge e pede justificativa.
      const pendentes = divergenciasPendentes(e)
      if (pendentes) {
        setDivergencias(pendentes)
        return
      }
      setErro(mensagemDeErro(e, 'Não foi possível registrar.'))
      onFalha?.()
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Modal open={item !== null} onClose={onFechar} title="Registrar administração">
      {item && (
        <div className="space-y-3">
          <div className="text-sm text-textMuted">{rotuloDoItem(item)}</div>
          <dl aria-label="Dose a registrar" className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded-lg bg-muted px-3 py-2 text-sm">
            <dt className="text-muted-foreground">Residente</dt><dd className="font-medium">{nomeResidente || '—'}</dd>
            <dt className="text-muted-foreground">Medicamento</dt><dd className="font-medium">{item.medicacao?.medicamento || '—'}</dd>
            <dt className="text-muted-foreground">Dose</dt><dd>{[item.medicacao?.dose, item.medicacao?.unidade].filter(Boolean).join(' ') || '—'}</dd>
            <dt className="text-muted-foreground">Via</dt><dd>{item.medicacao?.via || '—'}</dd>
            <dt className="text-muted-foreground">Horário previsto</dt><dd>{formatarHoraDoItem(item.previsto_em)}</dd>
          </dl>

          <label className="block text-sm font-medium" htmlFor="resultado-dose">Resultado</label>
          <select id="resultado-dose" className="input" value={form.resultadoDose}
            onChange={e => setForm({ ...form, resultadoDose: e.target.value as ResultadoDose })}>
            <option value="administrada">Administrada</option>
            <option value="recusada">Recusada</option>
            <option value="omitida">Omitida</option>
          </select>
          {form.resultadoDose === 'administrada' ? (
            <>
              <label className="block text-sm font-medium" htmlFor="quantidade-dose">Quantidade administrada</label>
              <input id="quantidade-dose" className="input" type="number" min="0" step="any"
                placeholder="Quantidade realizada (obrigatória)" value={form.quantidade}
                onChange={e => { setForm({ ...form, quantidade: e.target.value }); setDivergencias(null) }} />
            </>
          ) : (
            <input className="input" placeholder="Justificativa (obrigatória)" value={form.justificativa}
              onChange={e => setForm({ ...form, justificativa: e.target.value })} />
          )}
          <input className="input" placeholder="Observação (opcional)" value={form.observacao}
            onChange={e => setForm({ ...form, observacao: e.target.value })} />

          {divergencias && (
            <div role="alert" aria-label="Confira antes de registrar" className="space-y-2 rounded-card border border-alerta bg-alerta-soft p-3">
              <p className="text-sm font-semibold">Confira antes de registrar:</p>
              <ul className="list-disc space-y-1 pl-5 text-sm">{divergencias.map(d => <li key={d.chave}>{d.texto}</li>)}</ul>
              <label className="block text-sm font-medium" htmlFor="justificativa-divergencia">Justificativa (obrigatória)</label>
              <textarea id="justificativa-divergencia" className="input min-h-16 w-full" value={form.justificativaDivergencia}
                onChange={e => setForm({ ...form, justificativaDivergencia: e.target.value })} />
            </div>
          )}

          {erro && <div className="text-sm text-danger" role="alert">{erro}</div>}

          <button onClick={confirmar} disabled={salvando || (divergencias !== null && !form.justificativaDivergencia.trim())}
            className="btn-primary w-full disabled:opacity-60">
            {salvando ? 'Registrando…' : divergencias ? 'Registrar mesmo assim' : 'Confirmar'}
          </button>
        </div>
      )}
    </Modal>
  )
}
