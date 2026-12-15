import { useState } from 'react'
import { mensagemDeErro } from '../../services/api'
import { configuracoesApi, type Configuracoes } from '../../services/configuracoes'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Label } from '../ui/input'

// E4.2 (P19): escalas do catálogo (backend/src/application/escalas.py). Nenhuma
// vem marcada: o requisito é configurável, sem fixar.
export const ESCALAS_ADMISSAO: { codigo: string; rotulo: string }[] = [
  { codigo: 'katz', rotulo: 'Katz (atividades básicas)' },
  { codigo: 'lawton', rotulo: 'Lawton (atividades instrumentais)' },
  { codigo: 'morse', rotulo: 'Morse (risco de queda)' },
  { codigo: 'braden', rotulo: 'Braden (risco de lesão por pressão)' },
]

/** Uma linha por documento; vazias e repetidas somem (o backend confere de novo). */
export function documentosDoTexto(texto: string): string[] {
  const vistos = new Set<string>()
  return texto.split('\n').map(t => t.trim()).filter(t => {
    const chave = t.toLowerCase()
    if (!t || vistos.has(chave)) return false
    vistos.add(chave)
    return true
  })
}

/** Pós-QA E4.2 (D1, D2, D16; P19): o que cada etapa da admissão exige nesta ILPI. */
export function RequisitosAdmissaoConfig({ dados, editavel, aoSalvar }: {
  dados: Configuracoes
  editavel: boolean
  aoSalvar: (d: Configuracoes) => void
}) {
  const [documentos, setDocumentos] = useState((dados.documentos_obrigatorios_admissao ?? []).join('\n'))
  const [escalas, setEscalas] = useState<string[]>(dados.escalas_obrigatorias_admissao ?? [])
  const [grau, setGrau] = useState(!!dados.grau_obrigatorio_admissao)
  const [aviso, setAviso] = useState<{ tipo: 'success' | 'error'; texto: string } | null>(null)
  const [salvando, setSalvando] = useState(false)

  async function salvar() {
    setAviso(null)
    setSalvando(true)
    try {
      const salvo = await configuracoesApi.salvar({
        documentos_obrigatorios_admissao: documentosDoTexto(documentos),
        escalas_obrigatorias_admissao: escalas,
        grau_obrigatorio_admissao: grau,
      })
      setDocumentos((salvo.documentos_obrigatorios_admissao ?? []).join('\n'))
      aoSalvar(salvo)
      setAviso({ tipo: 'success', texto: 'Requisitos da admissão salvos.' })
    } catch (e) {
      setAviso({ tipo: 'error', texto: mensagemDeErro(e, 'Não foi possível salvar os requisitos.') })
    } finally {
      setSalvando(false)
    }
  }

  return (
    <section aria-labelledby="requisitos-admissao" className="space-y-4 rounded-card border border-border bg-card p-4">
      <div>
        <h2 id="requisitos-admissao" className="font-semibold text-foreground">Requisitos da admissão</h2>
        <p className="text-apoio text-muted-foreground">
          O que precisa estar pronto para a admissão avançar. Cada item que faltar aparece pelo nome na etapa e impede o avanço.
          Nada vem marcado: a instituição decide.
        </p>
      </div>
      {aviso && <Alert variant={aviso.tipo}>{aviso.texto}</Alert>}
      <div className="space-y-1">
        <Label htmlFor="req-documentos">Documentos obrigatórios (um por linha)</Label>
        <textarea id="req-documentos" rows={4} disabled={!editavel} value={documentos} onChange={e => setDocumentos(e.target.value)}
          placeholder={'Ex.:\nRG\nCPF\nCartão do SUS'}
          className="w-full rounded-lg border border-input bg-card px-3 py-2 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40" />
        <p className="text-xs text-muted-foreground">O documento precisa estar cadastrado com o mesmo nome e validado.</p>
      </div>
      <fieldset disabled={!editavel} className="space-y-2">
        <legend className="text-sm font-semibold text-foreground">Escalas aplicadas na admissão</legend>
        {ESCALAS_ADMISSAO.map(e => (
          <label key={e.codigo} className="flex min-h-[44px] items-center gap-3 text-sm">
            <input type="checkbox" className="size-5" checked={escalas.includes(e.codigo)}
              onChange={ev => setEscalas(atual => ev.target.checked ? [...atual, e.codigo] : atual.filter(c => c !== e.codigo))} />
            {e.rotulo}
          </label>
        ))}
        <label className="flex min-h-[44px] items-center gap-3 text-sm">
          <input type="checkbox" className="size-5" checked={grau} onChange={ev => setGrau(ev.target.checked)} />
          Exigir o grau de dependência confirmado antes de sair de Avaliações
        </label>
      </fieldset>
      {editavel && (
        <Button type="button" onClick={() => { void salvar() }} disabled={salvando}>
          {salvando ? 'Salvando…' : 'Salvar requisitos'}
        </Button>
      )}
    </section>
  )
}
