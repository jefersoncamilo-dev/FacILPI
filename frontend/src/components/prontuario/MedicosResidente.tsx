import { useCallback, useEffect, useState } from 'react'
import { Stethoscope } from 'lucide-react'
import { mensagemDeErro } from '../../services/api'
import { vinculoMedicoApi, type MedicoDisponivel, type VinculoMedico } from '../../services/vinculoMedico'
import { Button } from '../ui/button'
import { Label } from '../ui/input'
import { Alert } from '../ui/feedback'

const SELECT = 'flex h-12 w-full rounded-lg border border-input bg-card px-3 text-[16px] text-foreground focus-visible:border-brand-strong focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring/40'

/**
 * #383 (E2.2, P15): médicos que acompanham a residente. Só o médico vinculado
 * abre a ficha e prescreve; quem atualiza residentes vincula e encerra.
 * Encerrar não apaga: o vínculo fica no histórico.
 */
export function MedicosResidente({ residenteId, podeEditar }: { residenteId: string; podeEditar: boolean }) {
  const [vinculos, setVinculos] = useState<VinculoMedico[] | null>(null)
  const [medicos, setMedicos] = useState<MedicoDisponivel[]>([])
  const [escolhido, setEscolhido] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  const carregar = useCallback(() => {
    vinculoMedicoApi.listar(residenteId).then(setVinculos).catch(() => setVinculos(null))
  }, [residenteId])

  useEffect(() => { carregar() }, [carregar])
  useEffect(() => {
    if (podeEditar) vinculoMedicoApi.medicos().then(setMedicos).catch(() => setMedicos([]))
  }, [podeEditar])

  async function agir(fn: () => Promise<unknown>) {
    setSalvando(true)
    setErro('')
    try {
      await fn()
      setEscolhido('')
      carregar()
    } catch (e) {
      setErro(mensagemDeErro(e, 'Não foi possível salvar o vínculo agora.'))
    } finally {
      setSalvando(false)
    }
  }

  if (vinculos === null) return null
  const vinculados = new Set(vinculos.map(v => v.funcionario_id))
  const disponiveis = medicos.filter(m => !vinculados.has(m.funcionario_id))

  return (
    <section aria-label="Médicos que acompanham" className="glass space-y-3 rounded-card p-5">
      <h2 className="flex items-center gap-2 font-display text-titulo-secao text-brand-ink">
        <Stethoscope className="size-5" aria-hidden="true" /> Médicos que acompanham
      </h2>
      {vinculos.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nenhum médico vinculado. Sem vínculo, o médico não abre a ficha nem prescreve.</p>
      ) : (
        <ul className="space-y-2">
          {vinculos.map(v => (
            <li key={v.id} className="flex flex-wrap items-center justify-between gap-2">
              <span>{v.medico_nome ?? 'Médico'}</span>
              {podeEditar && (
                <Button variant="outline" disabled={salvando} onClick={() => agir(() => vinculoMedicoApi.encerrar(v.id))}>
                  Encerrar vínculo
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {podeEditar && disponiveis.length > 0 && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-56 flex-1 space-y-2">
            <Label htmlFor="vinculo-medico">Vincular médico</Label>
            <select id="vinculo-medico" className={SELECT} value={escolhido} onChange={e => setEscolhido(e.target.value)}>
              <option value="">Selecione…</option>
              {disponiveis.map(m => <option key={m.funcionario_id} value={m.funcionario_id}>{m.nome}</option>)}
            </select>
          </div>
          <Button disabled={!escolhido || salvando} onClick={() => agir(() => vinculoMedicoApi.vincular(residenteId, escolhido))}>
            Vincular
          </Button>
        </div>
      )}
      {erro && <Alert variant="error">{erro}</Alert>}
    </section>
  )
}
