import { describe, it, expect } from 'vitest'
import { act, renderHook, waitFor } from '@testing-library/react'
import { useCarga } from '../hooks/useCarga'

function adiada<T>() {
  let resolver!: (v: T) => void
  let rejeitar!: (e: unknown) => void
  const promessa = new Promise<T>((res, rej) => { resolver = res; rejeitar = rej })
  return { promessa, resolver, rejeitar }
}

describe('E3.1/E3.2: useCarga', () => {
  it('resposta antiga que chega atrasada não sobrescreve a mais recente', async () => {
    const primeira = adiada<string[]>()
    const segunda = adiada<string[]>()
    const filas = [primeira.promessa, segunda.promessa]
    const { result } = renderHook(() => useCarga(() => filas.shift()!))
    expect(result.current.carga.status).toBe('carregando')
    act(() => { void result.current.recarregar() })
    await act(async () => { segunda.resolver(['nova']) })
    await act(async () => { primeira.resolver(['antiga']) })
    expect(result.current.carga).toEqual({ status: 'ok', dados: ['nova'] })
  })

  it('chave nova volta a "carregando" sem mostrar o dado da anterior; ajustar aplica na hora', async () => {
    const dados: Record<string, string[]> = { a: ['de A'], b: ['de B'] }
    const pendente = adiada<string[]>()
    const { result, rerender } = renderHook(({ k }) => useCarga(() => (k === 'b' ? pendente.promessa : Promise.resolve(dados[k])), [k]),
      { initialProps: { k: 'a' } })
    await waitFor(() => expect(result.current.carga).toEqual({ status: 'ok', dados: ['de A'] }))
    act(() => result.current.ajustar(l => ['novo', ...l]))
    expect(result.current.carga).toEqual({ status: 'ok', dados: ['novo', 'de A'] })
    rerender({ k: 'b' })
    expect(result.current.carga.status).toBe('carregando')
    await act(async () => { pendente.resolver(dados.b) })
    expect(result.current.carga).toEqual({ status: 'ok', dados: ['de B'] })
  })

  it('403 é negativa, não erro nem lista vazia; sem buscar, não consulta', async () => {
    const { result } = renderHook(() => useCarga(() => Promise.reject({ response: { status: 403 } })))
    await waitFor(() => expect(result.current.carga.status).toBe('negado'))
    const parado = renderHook(() => useCarga<string[]>(null))
    expect(parado.result.current.carga.status).toBe('carregando')
  })
})
