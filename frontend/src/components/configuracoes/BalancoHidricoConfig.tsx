import { useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { mensagemDeErro } from '../../services/api'
import { configuracoesApi, type Configuracoes } from '../../services/configuracoes'
import { VOLUME_MAXIMO_ML } from '../../services/balancoHidrico'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Input, Label } from '../ui/input'

const HORA_PADRAO = 7
export const MEDIDAS_MAXIMO = 12
type Linha = { nome: string; ml: string }

/** Linhas preenchidas viram medidas; linha vazia some. O backend confere de novo (nome repetido, 1 a 5.000 mL). */
export function medidasDasLinhas(linhas: Linha[]): { nome: string; volume_ml: number }[] {
  return linhas.filter(l => l.nome.trim() || l.ml.trim()).map(l => ({ nome: l.nome.trim(), volume_ml: Number(l.ml) }))
}

/**
 * S6.4 (#467): hora de início do período de 24 h do balanço e as medidas rápidas da casa
 * (ex.: "Copo" 200 mL). O volume da medida é da ILPI; o registro guarda o nome e os mL do momento.
 */
export function BalancoHidricoConfig({ dados, editavel, aoSalvar }: {
  dados: Configuracoes
  editavel: boolean
  aoSalvar: (d: Configuracoes) => void
}) {
  const [hora, setHora] = useState(dados.balanco_hidrico_hora_inicio ?? HORA_PADRAO)
  const [linhas, setLinhas] = useState<Linha[]>((dados.balanco_hidrico_medidas ?? []).map(m => ({ nome: m.nome, ml: String(m.volume_ml) })))
  const [aviso, setAviso] = useState<{ tipo: 'success' | 'error'; texto: string } | null>(null)
  const [salvando, setSalvando] = useState(false)

  function mudar(i: number, campo: keyof Linha, valor: string) {
    setLinhas(atual => atual.map((l, j) => (j === i ? { ...l, [campo]: campo === 'ml' ? valor.replace(/\D/g, '') : valor } : l)))
  }

  async function salvar() {
    const medidas = medidasDasLinhas(linhas)
    if (medidas.some(m => !m.nome || !Number.isInteger(m.volume_ml) || m.volume_ml < 1 || m.volume_ml > VOLUME_MAXIMO_ML)) {
      setAviso({ tipo: 'error', texto: `Cada medida precisa de nome e de 1 a ${VOLUME_MAXIMO_ML.toLocaleString('pt-BR')} mL.` })
      return
    }
    setAviso(null)
    setSalvando(true)
    try {
      const salvo = await configuracoesApi.salvar({ balanco_hidrico_hora_inicio: hora, balanco_hidrico_medidas: medidas })
      setLinhas((salvo.balanco_hidrico_medidas ?? []).map(m => ({ nome: m.nome, ml: String(m.volume_ml) })))
      aoSalvar(salvo)
      setAviso({ tipo: 'success', texto: 'Balanço hídrico salvo.' })
    } catch (e) {
      setAviso({ tipo: 'error', texto: mensagemDeErro(e, 'Não foi possível salvar o balanço hídrico.') })
    } finally {
      setSalvando(false)
    }
  }

  return (
    <section aria-labelledby="config-balanco" className="space-y-4 rounded-card border border-border bg-card p-4">
      <div>
        <h2 id="config-balanco" className="font-semibold text-foreground">Balanço hídrico</h2>
        <p className="text-apoio text-muted-foreground">
          O balanço soma 24 horas a partir desta hora. As medidas da casa aparecem como botões no registro;
          mudar o volume aqui não altera o que já foi registrado.
        </p>
      </div>
      {aviso && <Alert variant={aviso.tipo}>{aviso.texto}</Alert>}
      <div className="space-y-1">
        <Label htmlFor="bh-hora-inicio">Início do período</Label>
        <select id="bh-hora-inicio" disabled={!editavel} value={hora} onChange={e => setHora(Number(e.target.value))}
          className="h-11 w-full max-w-[10rem] rounded-lg border border-input bg-card px-3 text-[16px]">
          {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>)}
        </select>
      </div>
      <fieldset disabled={!editavel} className="space-y-2">
        <legend className="text-sm font-semibold text-foreground">Medidas da casa</legend>
        {linhas.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma medida. O registro fica só em mL.</p>}
        {linhas.map((l, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1 basis-40 space-y-1">
              <Label htmlFor={`bh-medida-nome-${i}`}>Nome</Label>
              <Input id={`bh-medida-nome-${i}`} maxLength={40} placeholder="Ex.: Copo" value={l.nome} onChange={e => mudar(i, 'nome', e.target.value)} />
            </div>
            <div className="w-28 space-y-1">
              <Label htmlFor={`bh-medida-ml-${i}`}>mL</Label>
              <Input id={`bh-medida-ml-${i}`} inputMode="numeric" value={l.ml} onChange={e => mudar(i, 'ml', e.target.value)} />
            </div>
            <Button type="button" variant="ghost" size="icon" aria-label={`Remover ${l.nome || 'medida'}`}
              onClick={() => setLinhas(atual => atual.filter((_, j) => j !== i))}>
              <Trash2 aria-hidden="true" />
            </Button>
          </div>
        ))}
        {linhas.length < MEDIDAS_MAXIMO && (
          <Button type="button" variant="outline" onClick={() => setLinhas(atual => [...atual, { nome: '', ml: '' }])}>
            <Plus aria-hidden="true" /> Adicionar medida
          </Button>
        )}
      </fieldset>
      {editavel && (
        <Button type="button" onClick={() => { void salvar() }} disabled={salvando}>
          {salvando ? 'Salvando…' : 'Salvar balanço hídrico'}
        </Button>
      )}
    </section>
  )
}
