import { useCallback, useEffect, useState } from 'react'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { getAlergias, type Alergia } from '../services/alergias'

const PAGINA = 500
// Teto de segurança: 10 páginas = 5.000 alergias ativas na ILPI.
const MAX_PAGINAS = 10

/**
 * #344: alergias de UM residente (com histórico), só com `alergias:ler`.
 * `alergias` é undefined sem permissão ou antes da consulta; [] = consultado e
 * sem registro ("não informado"). `recarregar` após registrar/inativar.
 * `carregando`: pode ler e a primeira consulta ainda não voltou (a tela não
 * mostra o texto antigo nesse intervalo, para não piscar a anotação anterior).
 */
export function useAlergiasResidente(residenteId: string | undefined) {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status === 'ok' && pode('alergias:ler')
  const [todas, setTodas] = useState<Alergia[] | undefined>(undefined)
  const [erro, setErro] = useState(false)
  const [versao, setVersao] = useState(0)

  useEffect(() => {
    if (!podeLer || !residenteId) {
      setTodas(undefined)
      return
    }
    let vivo = true
    getAlergias({ residenteId, incluirInativas: true })
      .then(d => { if (vivo) { setTodas(d); setErro(false) } })
      .catch(() => { if (vivo) { setTodas(undefined); setErro(true) } })
    return () => { vivo = false }
  }, [podeLer, residenteId, versao])

  const recarregar = useCallback(() => setVersao(v => v + 1), [])
  const ativas = todas?.filter(a => a.ativa)
  const carregando = podeLer && !!residenteId && todas === undefined && !erro
  return { podeLer, todas, ativas, erro, carregando, recarregar }
}

/**
 * #344: alergias ATIVAS de todos os residentes da ILPI, para a lista. Sem
 * `alergias:ler`, `alergiasDe` devolve undefined (a tela não afirma nada).
 * `carregando`: pode ler e a consulta ainda não voltou.
 */
export function useAlergiasAtivas() {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status === 'ok' && pode('alergias:ler')
  const [porResidente, setPorResidente] = useState<Map<string, Alergia[]> | null>(null)
  const [erro, setErro] = useState(false)

  useEffect(() => {
    if (!podeLer) {
      setPorResidente(null)
      return
    }
    let vivo = true
    setErro(false)
    ;(async () => {
      const mapa = new Map<string, Alergia[]>()
      for (let pagina = 0; pagina < MAX_PAGINAS; pagina++) {
        const data = await getAlergias({ skip: pagina * PAGINA, limit: PAGINA })
        for (const a of data || []) mapa.set(a.residente_id, [...(mapa.get(a.residente_id) ?? []), a])
        if (!data || data.length < PAGINA) break
      }
      if (vivo) setPorResidente(mapa)
    })().catch(() => { if (vivo) { setPorResidente(null); setErro(true) } })
    return () => { vivo = false }
  }, [podeLer])

  const alergiasDe = useCallback(
    (residenteId: string): Alergia[] | undefined => (porResidente ? porResidente.get(residenteId) ?? [] : undefined),
    [porResidente],
  )
  const carregando = podeLer && porResidente === null && !erro
  return { alergiasDe, carregando }
}
