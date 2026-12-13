import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import { api, mensagemDeErro } from '../../services/api'
import { Button } from '../ui/button'
import { Alert } from '../ui/feedback'
import { Dialog, DialogContent } from '../ui/dialog'
import { CamposCadastro, cadastroDe, payloadCadastro, type CadastroResidente } from './CamposCadastro'

/**
 * Pós-QA E4.1: completar o cadastro depois (RG, foto, restrição alimentar,
 * identificação civil). Envia só o que mudou; a auditoria guarda antes e depois.
 */
export function EditarCadastroModal({ residente, aberto, aoFechar, aoSalvar }: {
  residente: Partial<Record<keyof CadastroResidente, string | null>> & { id: string }
  aberto: boolean
  aoFechar: () => void
  aoSalvar: () => void
}) {
  const [inicial] = useState(() => cadastroDe(residente))
  const [form, setForm] = useState<CadastroResidente>(inicial)
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    const antes = payloadCadastro(inicial)
    const mudou = Object.fromEntries(Object.entries(payloadCadastro(form)).filter(([k, v]) => antes[k] !== v))
    if (Object.keys(mudou).length === 0) { aoFechar(); return }
    setSalvando(true)
    try {
      await api.put(`/residentes/${residente.id}`, mudou)
      aoSalvar()
    } catch (err) {
      setErro(mensagemDeErro(err, 'Não foi possível salvar o cadastro.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Dialog open={aberto} onOpenChange={a => { if (!a) aoFechar() }}>
      <DialogContent title="Editar cadastro" description="Dados de identificação e restrição alimentar do residente.">
        <form onSubmit={salvar} className="space-y-4">
          {/* O PUT ignora texto vazio: na edição troca-se a foto, não se apaga. */}
          <CamposCadastro form={form} onChange={setForm} prefixo="editar" podeTirarFoto={false} />
          {erro && <Alert variant="error">{erro}</Alert>}
          <Button type="submit" className="w-full" disabled={salvando}>
            {salvando ? <><Loader2 className="animate-spin" aria-hidden="true" /> Salvando…</> : 'Salvar cadastro'}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
