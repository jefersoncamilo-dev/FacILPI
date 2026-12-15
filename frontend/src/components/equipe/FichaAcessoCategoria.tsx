import { useEffect, useState } from 'react'
import { mensagemDeErro } from '../../services/api'
import { equipeApi } from '../../services/equipe'
import { CATEGORIAS, ROTULO_CATEGORIA, dimensionamentoApi, type CategoriaAssistencial } from '../../services/dimensionamento'
import type { Funcionario, Perfil, User } from '../../types/equipe'

/**
 * #385 (E2.6): na ficha da pessoa, a categoria do dimensionamento (D5, lista) e o
 * perfil de acesso. Trocar o perfil não recria o usuário nem gera senha; a troca
 * fica na auditoria com antes e depois (backend). Cada parte só aparece para quem
 * pode alterá-la.
 */
export function FichaAcessoCategoria({ funcionario, usuario, perfis, podeCategoria, podePerfil, aoTrocar }: {
  funcionario: Funcionario
  usuario: User | null
  perfis: Perfil[]
  podeCategoria: boolean
  podePerfil: boolean
  aoTrocar?: () => void
}) {
  const [categoria, setCategoria] = useState<CategoriaAssistencial | '' | null>(null)
  const atual = usuario?.perfis?.[0]?.id ?? ''
  const [perfilId, setPerfilId] = useState(atual)
  const [aviso, setAviso] = useState('')
  const [erro, setErro] = useState('')
  const [salvando, setSalvando] = useState(false)

  useEffect(() => { setPerfilId(atual) }, [atual])
  useEffect(() => {
    if (!podeCategoria) return
    dimensionamentoApi.categorias()
      .then(lista => setCategoria(lista.find(c => c.funcionario_id === funcionario.id)?.categoria ?? ''))
      .catch(() => setCategoria(null))
  }, [podeCategoria, funcionario.id])

  async function salvar(fn: () => Promise<unknown>, ok: string) {
    setSalvando(true)
    setErro('')
    setAviso('')
    try {
      await fn()
      setAviso(ok)
      aoTrocar?.()
    } catch (e) {
      setErro(mensagemDeErro(e, 'Não foi possível salvar agora.'))
    } finally {
      setSalvando(false)
    }
  }

  const mostrarPerfil = podePerfil && !!usuario && perfis.length > 0
  if (!mostrarPerfil && !(podeCategoria && categoria !== null)) return null

  return (
    <div className="p-3 rounded-xl bg-muted border border-border space-y-3" aria-label="Acesso e categoria" role="group">
      {podeCategoria && categoria !== null && (
        <div>
          <label htmlFor="ficha-categoria" className="text-xs text-textMuted font-medium">Categoria no dimensionamento</label>
          <select id="ficha-categoria" className="input mt-1" value={categoria} disabled={salvando}
                  onChange={e => {
                    const valor = e.target.value as CategoriaAssistencial | ''
                    setCategoria(valor)
                    salvar(() => dimensionamentoApi.definirCategoria(funcionario.id, valor || null), 'Categoria salva.')
                  }}>
            <option value="">Sem categoria</option>
            {CATEGORIAS.map(c => <option key={c} value={c}>{ROTULO_CATEGORIA[c]}</option>)}
          </select>
        </div>
      )}
      {mostrarPerfil && (
        <div className="space-y-2">
          <label htmlFor="ficha-perfil" className="text-xs text-textMuted font-medium">Perfil de acesso</label>
          <div className="flex flex-wrap gap-2">
            <select id="ficha-perfil" className="input flex-1 min-w-48" value={perfilId} disabled={salvando}
                    onChange={e => setPerfilId(e.target.value)}>
              {!atual && <option value="">Sem perfil</option>}
              {perfis.filter(p => p.situacao === 'ativo').map(p => <option key={p.id} value={p.id}>{p.nome}</option>)}
            </select>
            <button type="button" className="btn-secondary" disabled={salvando || !perfilId || perfilId === atual}
                    onClick={() => salvar(() => equipeApi.trocarPerfil(usuario!.id, perfilId), 'Perfil trocado. Vale no próximo acesso da pessoa.')}>
              Trocar perfil
            </button>
          </div>
          <p className="text-xs text-textMuted">A senha não muda. A troca fica registrada na auditoria.</p>
        </div>
      )}
      {aviso && <p role="status" className="text-sm text-primary">{aviso}</p>}
      {erro && <p role="alert" className="text-sm text-danger">{erro}</p>}
    </div>
  )
}
