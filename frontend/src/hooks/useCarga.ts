import { useCallback, useEffect, useRef, useState } from 'react'
import { mensagemDeErro } from '../services/api'

/**
 * E3.1/E3.2 (Princípio 7): carga de dados com retorno imediato, comum a todas as telas.
 *
 * - `carregando` enquanto não há resposta: nunca lista vazia antes de carregar.
 * - `negado` (403) separado de `erro`: a tela mostra a negativa, não "vazio".
 * - A chave mudou (outro residente, outra versão do PAIS): volta a `carregando`,
 *   sem mostrar o dado da chave anterior.
 * - Só a resposta mais recente vale: uma carga antiga que chega atrasada (rede
 *   lenta, servidor acordando) não sobrescreve a lista já atualizada.
 * - `ajustar` aplica na hora o que o backend devolveu ao salvar (o item novo
 *   aparece sem esperar a nova consulta); `recarregar` confirma em seguida.
 */
export type Carga<T> =
  | { status: 'carregando' }
  | { status: 'ok'; dados: T }
  | { status: 'negado' }
  | { status: 'erro'; mensagem: string }

export function useCarga<T>(buscar: (() => Promise<T>) | null, chave: readonly unknown[] = [],
                            mensagemPadrao = 'Não foi possível carregar.') {
  const [carga, setCarga] = useState<Carga<T>>({ status: 'carregando' })
  const seq = useRef(0)
  const buscarRef = useRef(buscar)
  buscarRef.current = buscar
  const padraoRef = useRef(mensagemPadrao)
  padraoRef.current = mensagemPadrao

  const executar = useCallback(async (limpar: boolean) => {
    const fn = buscarRef.current
    const meu = ++seq.current
    if (!fn) return
    if (limpar) setCarga({ status: 'carregando' })
    try {
      const dados = await fn()
      if (meu === seq.current) setCarga({ status: 'ok', dados })
    } catch (e) {
      if (meu !== seq.current) return
      const status = (e as { response?: { status?: number } })?.response?.status
      setCarga(status === 403 ? { status: 'negado' } : { status: 'erro', mensagem: mensagemDeErro(e, padraoRef.current) })
    }
  }, [])

  const ativo = buscar !== null
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void executar(true) }, [executar, ativo, ...chave])

  /** Nova consulta sem apagar o que está na tela (depois de salvar). */
  const recarregar = useCallback(() => executar(false), [executar])

  /** Atualização local imediata (ex.: inserir o item que o POST devolveu). */
  const ajustar = useCallback((fn: (dados: T) => T) => {
    setCarga(c => (c.status === 'ok' ? { status: 'ok', dados: fn(c.dados) } : c))
  }, [])

  return { carga, recarregar, ajustar }
}

/** Destaca por alguns segundos o item recém-salvo (Princípio 7). */
export function useDestaque(ms = 4000) {
  const [id, setId] = useState<string | null>(null)
  useEffect(() => {
    if (id === null) return
    const t = setTimeout(() => setId(null), ms)
    return () => clearTimeout(t)
  }, [id, ms])
  return [id, setId] as const
}

/** Classe do item destacado: mesma em toda lista. */
export const CLASSE_DESTAQUE = 'ring-2 ring-primary/50 bg-primary/5 transition-colors'
