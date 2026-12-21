import { useEffect, useState } from 'react'
import { mensagemDeErro } from '../../services/api'
import { Modal } from '../Modal'
import {
  divergenciasPendentes, quantidadePrescrita, registrarAdministracao, registrarAdministracaoSobDemanda, rotuloDoItem,
  type Divergencia, type PlantaoItem, type ResultadoDose,
} from '../../services/plantao'
import { deCampoDataHora, formatarHoraDoItem, paraCampoDataHora } from '../../lib/tempo'

/** O que o cartão da dose precisa (o item do plantão ou a dose do dia na Medicação). */
export type DoseParaRegistrar = Pick<PlantaoItem, 'origem' | 'registro_id' | 'residente_id' | 'previsto_em' | 'descricao' | 'medicacao'> & {
  /** #437: "Dar agora" de uma prescrição "se necessário" (SOS): não há dose prevista; ela nasce com o registro. */
  sos?: { prescricao_id: string; indicacao?: string | null }
}

interface Form {
  resultadoDose: ResultadoDose
  quantidade: string
  justificativa: string
  observacao: string
  /** E1.3 (#372): justificativa pedida pela API quando há divergência. */
  justificativaDivergencia: string
  /** #437 (SOS): por que agora (obrigatório) e quando foi dado (`datetime-local`, hora da ILPI). */
  motivo: string
  quando: string
  /** #481: a pessoa mexeu no "Quando"? Intocado, o registro leva o instante do envio. */
  quandoEditado: boolean
}

/**
 * Instante enviado no registro do SOS.
 *
 * #481: o "Quando" já vem preenchido com o minuto em que o diálogo abriu. Se a
 * pessoa não mexeu nele, vale o instante do envio: quem demora mais de um
 * minuto no diálogo não registra a hora de quando abriu (e, logo depois da
 * ativação, o servidor recusaria: "Registro anterior a ativacao").
 *
 * Se mexeu, vale a hora escolhida. O campo vai até o minuto; no minuto
 * corrente vale o instante de agora, com os segundos (#437), pelo mesmo motivo.
 */
export function instanteDoSos(campo: string, editado: boolean, agora: Date = new Date()): Date {
  if (!editado) return agora
  const escolhido = deCampoDataHora(campo)
  if (!escolhido) return agora
  const diferenca = agora.getTime() - escolhido.getTime()
  return diferenca >= 0 && diferenca < 60_000 ? agora : escolhido
}

const formVazio = (item: DoseParaRegistrar | null): Form => ({
  resultadoDose: 'administrada', quantidade: quantidadePrescrita(item?.medicacao?.dose), justificativa: '', observacao: '',
  justificativaDivergencia: '', motivo: '', quando: paraCampoDataHora(), quandoEditado: false,
})

/**
 * Pós-QA E5.8: registrar (dar, recusar, não dar) uma dose. É o mesmo diálogo no
 * Meu Plantão e na Medicação do residente: mesma API, mesmas validações e o
 * mesmo aviso de divergência (E1.3). O instante é o de agora.
 *
 * #437: com `item.sos`, registra a dose "se necessário" (D13: dar ou recusar):
 * pede o motivo e a hora, e as divergências do SOS (intervalo mínimo, máximo em
 * 24 h, quantidade) vêm do servidor e pedem justificativa, sem bloquear (D11).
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
  const [form, setForm] = useState<Form>(() => formVazio(null))
  const [divergencias, setDivergencias] = useState<Divergencia[] | null>(null)
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    if (!item) return
    // E1.3 (#372): a quantidade já vem com a dose prescrita.
    setForm(formVazio(item))
    setDivergencias(null)
    setErro('')
  }, [item])

  // Espelha as validações condicionais do backend para não gastar uma ida com um 422 previsível.
  function validar(): string {
    if (item?.sos) {
      if (!form.motivo.trim()) return 'Informe o motivo: por que a dose é necessária agora.'
      if (form.quandoEditado) {
        const quando = deCampoDataHora(form.quando)
        if (!quando) return 'Informe quando a dose foi dada.'
        if (quando.getTime() > Date.now() + 60_000) return 'O horário não pode estar no futuro.'
      }
    }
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
    const comum = {
      ...(form.resultadoDose === 'administrada' ? { quantidade_realizada: Number(form.quantidade) } : {}),
      ...(form.justificativa.trim() ? { justificativa: form.justificativa.trim() } : {}),
      ...(form.observacao.trim() ? { observacao: form.observacao.trim() } : {}),
      ...(divergencias && form.justificativaDivergencia.trim()
        ? { justificativa_divergencia: form.justificativaDivergencia.trim() } : {}),
    }
    try {
      if (item.sos) {
        await registrarAdministracaoSobDemanda({
          prescricao_id: item.sos.prescricao_id,
          resultado: form.resultadoDose === 'recusada' ? 'recusada' : 'administrada',
          ocorrido_em: instanteDoSos(form.quando, form.quandoEditado).toISOString(),
          motivo: form.motivo.trim(),
          ...comum,
        })
      } else {
        await registrarAdministracao({
          dose_prevista_id: item.registro_id,
          resultado: form.resultadoDose,
          ocorrido_em: new Date().toISOString(),
          ...comum,
        })
      }
      onSalvo(item, form.resultadoDose)
    } catch (e) {
      // E1.3 (#372): divergência (quantidade, fora da janela; no SOS, intervalo e máximo) — mostra e pede justificativa.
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
    <Modal open={item !== null} onClose={onFechar} title={item?.sos ? 'Registrar dose se necessário' : 'Registrar administração'}>
      {item && (
        <div className="space-y-3">
          {!item.sos && <div className="text-sm text-textMuted">{rotuloDoItem(item)}</div>}
          <dl aria-label="Dose a registrar" className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded-lg bg-muted px-3 py-2 text-sm">
            <dt className="text-muted-foreground">Residente</dt><dd className="font-medium">{nomeResidente || '—'}</dd>
            <dt className="text-muted-foreground">Medicamento</dt><dd className="font-medium">{item.medicacao?.medicamento || '—'}</dd>
            <dt className="text-muted-foreground">Dose</dt><dd>{[item.medicacao?.dose, item.medicacao?.unidade].filter(Boolean).join(' ') || '—'}</dd>
            <dt className="text-muted-foreground">Via</dt><dd>{item.medicacao?.via || '—'}</dd>
            {item.sos
              ? <><dt className="text-muted-foreground">Indicação</dt><dd>{item.sos.indicacao || '—'}</dd></>
              : <><dt className="text-muted-foreground">Horário previsto</dt><dd>{formatarHoraDoItem(item.previsto_em)}</dd></>}
          </dl>

          {item.sos && (
            <>
              <label className="block text-sm font-medium" htmlFor="motivo-sos">Motivo: por que agora (obrigatório)</label>
              <input id="motivo-sos" className="input" placeholder="ex.: queixa de dor no joelho" value={form.motivo}
                onChange={e => setForm({ ...form, motivo: e.target.value })} />
              <label className="block text-sm font-medium" htmlFor="quando-sos">Quando</label>
              <input id="quando-sos" className="input" type="datetime-local" max={paraCampoDataHora()} value={form.quando}
                onChange={e => { setForm({ ...form, quando: e.target.value, quandoEditado: true }); setDivergencias(null) }} />
            </>
          )}

          <label className="block text-sm font-medium" htmlFor="resultado-dose">Resultado</label>
          <select id="resultado-dose" className="input" value={form.resultadoDose}
            onChange={e => { setForm({ ...form, resultadoDose: e.target.value as ResultadoDose }); setDivergencias(null) }}>
            <option value="administrada">Administrada</option>
            <option value="recusada">Recusada</option>
            {!item.sos && <option value="omitida">Omitida</option>}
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
