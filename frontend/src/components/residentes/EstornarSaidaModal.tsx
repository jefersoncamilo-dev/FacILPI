import { useEffect, useState } from 'react'
import { Modal } from '../Modal'
import { mensagemDeErro } from '../../services/api'
import { estornarSaida } from '../../services/saidaResidente'

interface Props {
  open: boolean
  onClose: () => void
  onEstornado: () => void
  residente: { id: string; nome: string }
}

const MOTIVO_MIN = 3
const MOTIVO_MAX = 500

// #308: desfaz uma saída registrada por engano. A saída não é apagada: fica no
// histórico como estornada, com quem desfez e o motivo. O leito não volta sozinho.
export function EstornarSaidaModal({ open, onClose, onEstornado, residente }: Props) {
  const [motivo, setMotivo] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    if (!open) return
    setMotivo('')
    setErro('')
  }, [open])

  async function confirmar() {
    if (motivo.trim().length < MOTIVO_MIN) return setErro('Informe o motivo para desfazer a saída.')
    setSalvando(true)
    setErro('')
    try {
      await estornarSaida(residente.id, motivo.trim())
      onEstornado()
    } catch (e) {
      setErro(mensagemDeErro(e, 'Não foi possível desfazer a saída.'))
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Desfazer saída do residente">
      <div className="space-y-4">
        <p className="text-sm text-textMuted">
          Residente: <span className="font-medium text-textMain">{residente.nome}</span>
        </p>
        <p className="text-sm text-textMain">
          Use quando a saída foi registrada por engano. O residente volta a ficar ativo; a saída continua no
          histórico como desfeita, com o seu nome e o motivo.
        </p>
        <p className="text-sm text-textMuted">
          Se o leito foi liberado na saída, ele não volta sozinho: aloque de novo em Quartos e leitos.
        </p>

        <div>
          <label className="block text-sm font-medium mb-1" htmlFor="estorno-motivo">Motivo</label>
          <textarea id="estorno-motivo" className="input" rows={3} maxLength={MOTIVO_MAX} value={motivo}
            onChange={e => setMotivo(e.target.value)} />
        </div>

        {erro && <div role="alert" className="text-sm text-danger">{erro}</div>}

        <button type="button" onClick={confirmar} disabled={salvando} className="btn-primary w-full disabled:opacity-60">
          {salvando ? 'Desfazendo…' : 'Desfazer saída'}
        </button>
      </div>
    </Modal>
  )
}
