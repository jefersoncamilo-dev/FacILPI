import { useState } from 'react'
import { mensagemDeErro } from '../../services/api'
import {
  configuracoesApi,
  type Configuracoes,
  type FaixaSinal,
  type LimitesSinais,
} from '../../services/configuracoes'
import { parseNumero } from '../../services/sinaisVitais'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Input, Label } from '../ui/input'

// E1.6 (#373, P6): faixas por sinal, preenchidas pela RT. Nada vem pronto:
// sem faixa, o sinal não é bloqueado nem alertado.
export const SINAIS_COM_FAIXA: { campo: keyof Omit<LimitesSinais, 'pa_invertida'>; rotulo: string; unidade: string }[] = [
  { campo: 'temperatura', rotulo: 'Temperatura', unidade: '°C' },
  { campo: 'pressao_sistolica', rotulo: 'PA sistólica', unidade: 'mmHg' },
  { campo: 'pressao_diastolica', rotulo: 'PA diastólica', unidade: 'mmHg' },
  { campo: 'frequencia_cardiaca', rotulo: 'Frequência cardíaca', unidade: 'bpm' },
  { campo: 'frequencia_respiratoria', rotulo: 'Frequência respiratória', unidade: 'irpm' },
  { campo: 'saturacao', rotulo: 'Saturação', unidade: '%' },
  { campo: 'glicemia', rotulo: 'Glicemia', unidade: 'mg/dL' },
]

const LIMITES: { chave: keyof FaixaSinal; rotulo: string }[] = [
  { chave: 'minimo_possivel', rotulo: 'Mínimo possível' },
  { chave: 'alerta_abaixo_de', rotulo: 'Alertar abaixo de' },
  { chave: 'alerta_acima_de', rotulo: 'Alertar acima de' },
  { chave: 'maximo_possivel', rotulo: 'Máximo possível' },
]

type Form = Record<string, string>

function paraForm(limites: LimitesSinais | null): Form {
  const form: Form = { pa_invertida: limites?.pa_invertida ?? '' }
  for (const s of SINAIS_COM_FAIXA) {
    for (const l of LIMITES) {
      const v = limites?.[s.campo]?.[l.chave]
      form[`${s.campo}.${l.chave}`] = v == null ? '' : String(v).replace('.', ',')
    }
  }
  return form
}

/** Monta o corpo; devolve erro de digitação em vez de enviar número inválido. */
export function montarLimites(form: Form): { erro: string | null; limites: LimitesSinais | null } {
  const limites: LimitesSinais = {}
  for (const s of SINAIS_COM_FAIXA) {
    const faixa: FaixaSinal = {}
    for (const l of LIMITES) {
      const valor = parseNumero(form[`${s.campo}.${l.chave}`] ?? '')
      if (valor === null) continue
      if (Number.isNaN(valor)) return { erro: `${s.rotulo}: "${l.rotulo}" deve ser um número.`, limites: null }
      faixa[l.chave] = valor
    }
    if (Object.keys(faixa).length) limites[s.campo] = faixa
  }
  if (form.pa_invertida === 'bloquear' || form.pa_invertida === 'avisar') limites.pa_invertida = form.pa_invertida
  return { erro: null, limites: Object.keys(limites).length ? limites : null }
}

export function FaixasSinaisConfig({ dados, editavel, aoSalvar }: {
  dados: Configuracoes
  editavel: boolean
  aoSalvar: (d: Configuracoes) => void
}) {
  const [form, setForm] = useState<Form>(() => paraForm(dados.limites_sinais_vitais))
  const [aviso, setAviso] = useState<{ tipo: 'success' | 'error'; texto: string } | null>(null)
  const [salvando, setSalvando] = useState(false)

  async function salvar() {
    setAviso(null)
    const { erro, limites } = montarLimites(form)
    if (erro) {
      setAviso({ tipo: 'error', texto: erro })
      return
    }
    setSalvando(true)
    try {
      const salvo = await configuracoesApi.salvar({ limites_sinais_vitais: limites })
      setForm(paraForm(salvo.limites_sinais_vitais))
      aoSalvar(salvo)
      setAviso({ tipo: 'success', texto: 'Faixas de sinais vitais salvas.' })
    } catch (e) {
      setAviso({ tipo: 'error', texto: mensagemDeErro(e, 'Não foi possível salvar as faixas.') })
    } finally {
      setSalvando(false)
    }
  }

  return (
    <section aria-labelledby="faixas-sinais" className="space-y-4 rounded-card border border-border bg-card p-4">
      <div>
        <h2 id="faixas-sinais" className="font-semibold text-foreground">Faixas de sinais vitais</h2>
        <p className="text-apoio text-muted-foreground">
          Fora da faixa possível, o valor é recusado (erro de digitação). Fora da faixa de alerta, o valor é aceito,
          fica destacado e vira alerta na Central e na Passagem de Plantão. Campo vazio: sem limite.
        </p>
      </div>
      {aviso && <Alert variant={aviso.tipo}>{aviso.texto}</Alert>}
      {SINAIS_COM_FAIXA.map(s => (
        <fieldset key={s.campo} disabled={!editavel} className="space-y-2">
          <legend className="text-sm font-semibold text-foreground">{s.rotulo} ({s.unidade})</legend>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {LIMITES.map(l => {
              const id = `faixa-${s.campo}-${l.chave}`
              const chave = `${s.campo}.${l.chave}`
              return (
                <div key={l.chave} className="space-y-1">
                  <Label htmlFor={id}>{l.rotulo}</Label>
                  <Input id={id} inputMode="decimal" value={form[chave] ?? ''}
                    onChange={e => setForm(f => ({ ...f, [chave]: e.target.value }))} />
                </div>
              )
            })}
          </div>
        </fieldset>
      ))}
      <div className="space-y-1">
        <Label htmlFor="faixa-pa-invertida">PA com sistólica menor ou igual à diastólica</Label>
        <select id="faixa-pa-invertida" disabled={!editavel} value={form.pa_invertida ?? ''}
          onChange={e => setForm(f => ({ ...f, pa_invertida: e.target.value }))}
          className="flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40">
          <option value="">Avisar e aceitar (padrão)</option>
          <option value="bloquear">Recusar o registro</option>
        </select>
      </div>
      {editavel && (
        <Button type="button" onClick={() => { void salvar() }} disabled={salvando}>
          {salvando ? 'Salvando…' : 'Salvar faixas'}
        </Button>
      )}
    </section>
  )
}
