import { useEffect, useRef, useState } from 'react'
import { Input, Label } from '../ui/input'
import type { ResultadoSubstituto } from './EstornarRegistro'
import {
  GRAVIDADES,
  formularioDeIntercorrencia,
  montarDadosIntercorrencia,
  type Gravidade,
  type Intercorrencia,
} from '../../services/intercorrencias'
import {
  SINAIS_VITAIS_CAMPOS,
  formularioDeSinal,
  montarDadosSinais,
  type SinalVital,
} from '../../services/sinaisVitais'
import { formularioDeAvaliacao, montarDadosAvaliacao, type Avaliacao } from '../../services/avaliacoes'

// #339: campos da versão correta no estorno, preenchidos com o registro
// estornado. Só conteúdo: residente, ILPI, autor e hora do fato vêm do original
// e da sessão (o backend recusa o resto). Os modais de registro continuam
// começando vazios de propósito; aqui é a correção do mesmo fato.

const AREA = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

/** Estado do formulário + aviso ao pai a cada mudança (inclusive o valor inicial). */
function useFormulario<F>(inicial: () => F, validar: (f: F) => ResultadoSubstituto, aoMudar: (r: ResultadoSubstituto) => void) {
  const [form, setForm] = useState(inicial)
  // Só o formulário dispara a validação: funções novas a cada render do pai
  // não podem reavisar o pai (laço de renderização).
  const fns = useRef({ validar, aoMudar })
  fns.current = { validar, aoMudar }
  useEffect(() => { fns.current.aoMudar(fns.current.validar(form)) }, [form])
  return [form, setForm] as const
}

export function CamposSubstitutoIntercorrencia({ id, registro, aoMudar }: {
  id: string; registro: Intercorrencia; aoMudar: (r: ResultadoSubstituto) => void
}) {
  const [f, setF] = useFormulario(() => formularioDeIntercorrencia(registro), montarDadosIntercorrencia, aoMudar)
  const texto = (k: 'sbarSituacao' | 'sbarContexto' | 'sbarAvaliacao' | 'sbarRecomendacao' | 'providencia', rotulo: string) => (
    <div className="space-y-1">
      <Label htmlFor={`${id}-${k}`}>{rotulo}</Label>
      <textarea id={`${id}-${k}`} rows={2} className={AREA} value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} />
    </div>
  )
  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <Label htmlFor={`${id}-tipo`}>Tipo</Label>
        <Input id={`${id}-tipo`} maxLength={100} autoComplete="off" value={f.tipo} onChange={e => setF({ ...f, tipo: e.target.value })} />
      </div>
      <div className="space-y-1">
        <Label htmlFor={`${id}-gravidade`}>Gravidade</Label>
        <select id={`${id}-gravidade`} className="input" value={f.gravidade}
          onChange={e => setF({ ...f, gravidade: e.target.value as Gravidade | '' })}>
          <option value="">Selecione</option>
          {GRAVIDADES.map(g => <option key={g.value} value={g.value}>{g.label}</option>)}
        </select>
      </div>
      {texto('sbarSituacao', 'Situação (S)')}
      {texto('sbarContexto', 'Contexto (B)')}
      {texto('sbarAvaliacao', 'Avaliação (A)')}
      {texto('sbarRecomendacao', 'Recomendação (R)')}
      {texto('providencia', 'Providência')}
    </div>
  )
}

export function CamposSubstitutoSinal({ id, registro, aoMudar }: {
  id: string; registro: SinalVital; aoMudar: (r: ResultadoSubstituto) => void
}) {
  const [f, setF] = useFormulario(() => formularioDeSinal(registro), montarDadosSinais, aoMudar)
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {SINAIS_VITAIS_CAMPOS.map(def => (
          <div key={def.campo} className="space-y-1">
            <Label htmlFor={`${id}-${def.campo}`}>{def.label} ({def.unidade})</Label>
            <Input id={`${id}-${def.campo}`} inputMode="decimal" autoComplete="off" value={f.valores[def.campo]}
              onChange={e => setF({ ...f, valores: { ...f.valores, [def.campo]: e.target.value } })} />
          </div>
        ))}
      </div>
      <div className="space-y-1">
        <Label htmlFor={`${id}-observacao`}>Observação</Label>
        <textarea id={`${id}-observacao`} rows={2} className={AREA} value={f.observacao}
          onChange={e => setF({ ...f, observacao: e.target.value })} />
      </div>
    </div>
  )
}

export function CamposSubstitutoAvaliacao({ id, registro, aoMudar }: {
  id: string; registro: Avaliacao; aoMudar: (r: ResultadoSubstituto) => void
}) {
  const [f, setF] = useFormulario(
    () => formularioDeAvaliacao(registro),
    // As respostas registradas acompanham o substituto como foram gravadas.
    form => montarDadosAvaliacao(form, registro.respostas),
    aoMudar,
  )
  const campo = (k: keyof typeof f, rotulo: string, extra: Record<string, unknown> = {}) => (
    <div className="space-y-1">
      <Label htmlFor={`${id}-${k}`}>{rotulo}</Label>
      <Input id={`${id}-${k}`} autoComplete="off" value={f[k]} onChange={e => setF({ ...f, [k]: e.target.value })} {...extra} />
    </div>
  )
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {campo('tipo', 'Tipo')}
        {campo('instrumento', 'Instrumento')}
        {campo('pontuacao', 'Pontuação', { inputMode: 'decimal' })}
        {campo('classificacao', 'Classificação')}
        {campo('validade', 'Validade', { type: 'date' })}
      </div>
      <div className="space-y-1">
        <Label htmlFor={`${id}-observacoes`}>Observações</Label>
        <textarea id={`${id}-observacoes`} rows={2} className={AREA} value={f.observacoes}
          onChange={e => setF({ ...f, observacoes: e.target.value })} />
      </div>
    </div>
  )
}
