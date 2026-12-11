import { useEffect, useMemo, useState } from 'react'
import { Modal } from '../Modal'
import { Alert, Badge } from '../ui/feedback'
import { equipeApi } from '../../services/equipe'
import type { Perfil, PerfilAdminCreate, PerfilPermissoes, Permissao } from '../../types/equipe'
import { rotuloModulo } from '../../lib/rotulos'
import { agruparPorArea, chaveDoNome, ehClinica, descricaoDoPerfil, moduloDaChave, nomeDoPerfil, type GrupoArea, type GrupoModulo } from '../../lib/catalogoPermissoes'

interface PerfilFormModalProps {
  open: boolean
  onClose: () => void
  perfil?: Perfil | null
  permissoes: Permissao[]
  allPerfis: Perfil[]
  onSubmitPerfil: (data: PerfilAdminCreate) => Promise<Perfil>
  onSubmitPermissoes: (perfilId: string, permissoes: string[]) => Promise<void>
  /** Sem `perfis:atribuir_permissao`, o perfil existente abre só para leitura. */
  somenteLeitura?: boolean
}

/**
 * Permissões atuais do perfil (UX-10 / #98). Antes a tela partia de "tudo
 * marcado" e o PUT, que substitui a lista inteira, concedia o que a pessoa não
 * desmarcou. Agora: perfil novo começa vazio; perfil existente parte do que o
 * backend diz que ele tem, e sem essa leitura não há edição.
 *
 * #368 (D6): as permissões aparecem por área do menu e por módulo, com nome e
 * descrição em português e sem a chave técnica. Conceder permissão clínica
 * pede confirmação. O perfil do sistema (Gestor/Administrador) só se lê.
 */
type Atuais =
  | { status: 'novo' }
  | { status: 'carregando' }
  | { status: 'erro' }
  | { status: 'ok'; dados: PerfilPermissoes }

export function PerfilFormModal({ open, onClose, perfil, permissoes, onSubmitPerfil, onSubmitPermissoes, somenteLeitura = false }: PerfilFormModalProps) {
  const [form, setForm] = useState<{ nome: string; descricao: string }>(() => ({ nome: perfil?.nome ?? '', descricao: perfil?.descricao ?? '' }))
  const [selectedPermissoes, setSelectedPermissoes] = useState<Set<string>>(() => new Set())
  const [atuais, setAtuais] = useState<Atuais>({ status: 'novo' })
  const [msg, setMsg] = useState('')
  const [saving, setSaving] = useState(false)
  const [createdPerfil, setCreatedPerfil] = useState<Perfil | null>(perfil || null)
  const [confirmandoClinicas, setConfirmandoClinicas] = useState(false)

  // O componente permanece montado com o modal fechado; sincroniza os
  // dados exibidos a cada abertura (novo perfil x gerenciar perfil distinto).
  useEffect(() => {
    if (!open) return
    setForm({ nome: perfil?.nome ?? '', descricao: perfil?.descricao ?? '' })
    setSelectedPermissoes(new Set())
    setMsg('')
    setCreatedPerfil(perfil || null)
    setConfirmandoClinicas(false)
    if (!perfil) { setAtuais({ status: 'novo' }); return }
    let vigente = true
    setAtuais({ status: 'carregando' })
    equipeApi.getPermissoesPerfil(perfil.id)
      .then(({ data }) => {
        if (!vigente) return
        setAtuais({ status: 'ok', dados: data })
        setSelectedPermissoes(new Set(data.permissoes.map(p => p.chave)))
      })
      .catch(() => { if (vigente) setAtuais({ status: 'erro' }) })
    return () => { vigente = false }
  }, [open, perfil])

  const areas = useMemo(() => agruparPorArea(permissoes.filter(p => !p.chave.includes('*'))), [permissoes])
  const porChave = useMemo(() => new Map(permissoes.map(p => [p.chave, p])), [permissoes])

  const originais = atuais.status === 'ok' ? new Set(atuais.dados.permissoes.map(p => p.chave)) : new Set<string>()
  const adicionadas = [...selectedPermissoes].filter(c => !originais.has(c))
  const removidas = [...originais].filter(c => !selectedPermissoes.has(c))
  const clinicasNovas = adicionadas.filter(c => ehClinica({ chave: c }))
  // Perfil novo: edita a partir do vazio. Existente: só com a leitura em mãos,
  // com permissão para atribuir, fora do perfil do sistema e sem permissão fora
  // do catálogo local (que o PUT apagaria).
  const podeEditar = atuais.status === 'novo' || (atuais.status === 'ok' && atuais.dados.editavel && !somenteLeitura)

  function togglePermissao(chave: string) {
    setConfirmandoClinicas(false)
    setSelectedPermissoes(prev => {
      const next = new Set(prev)
      if (next.has(chave)) next.delete(chave)
      else next.add(chave)
      return next
    })
  }

  function marcarModulo(grupo: GrupoModulo, marcar: boolean) {
    setConfirmandoClinicas(false)
    setSelectedPermissoes(prev => {
      const next = new Set(prev)
      for (const item of grupo.itens) {
        if (marcar) next.add(item.chave)
        else next.delete(item.chave)
      }
      return next
    })
  }

  function handleClose() {
    setForm({ nome: perfil?.nome ?? '', descricao: perfil?.descricao ?? '' })
    setSelectedPermissoes(new Set())
    setMsg('')
    setCreatedPerfil(perfil || null)
    setConfirmandoClinicas(false)
    onClose()
  }

  async function handleCreatePerfil(e: React.FormEvent) {
    e.preventDefault()
    setMsg('')
    const chave = chaveDoNome(form.nome)
    if (chave.length < 2) {
      setMsg('Use ao menos duas letras ou números no nome do perfil.')
      return
    }
    setSaving(true)
    try {
      const created = await onSubmitPerfil({ nome: form.nome.trim(), chave, descricao: form.descricao })
      setCreatedPerfil(created)
    } catch (e: any) {
      const detail = e.response?.data?.detail
      setMsg(typeof detail === 'string' ? detail : detail?.message || 'Erro ao criar perfil')
    } finally {
      setSaving(false)
    }
  }

  async function handleSavePermissoes() {
    if (!createdPerfil || !podeEditar) return
    if (clinicasNovas.length > 0 && !confirmandoClinicas) {
      setConfirmandoClinicas(true)
      return
    }
    setMsg('')
    setSaving(true)
    try {
      await onSubmitPermissoes(createdPerfil.id, Array.from(selectedPermissoes))
      handleClose()
    } catch (e: any) {
      const detail = e.response?.data?.detail
      setMsg(typeof detail === 'string' ? detail : detail?.message || 'Erro ao salvar permissões')
      setConfirmandoClinicas(false)
    } finally {
      setSaving(false)
    }
  }

  const semMudanca = atuais.status === 'ok' && adicionadas.length === 0 && removidas.length === 0
  const sistema = atuais.status === 'ok' && atuais.dados.perfil_sistema === true
  const titulo = !perfil ? 'Novo perfil' : podeEditar ? 'Editar perfil' : 'Permissões do perfil'

  return (
    <Modal open={open} onClose={handleClose} title={titulo}>
      {!createdPerfil ? (
        <form onSubmit={handleCreatePerfil} className="space-y-4">
          <div>
            <label htmlFor="perfil-nome" className="text-xs text-textMuted font-medium">Nome do perfil *</label>
            <input id="perfil-nome" className="input mt-1" value={form.nome} onChange={e => setForm({ ...form, nome: e.target.value })} required minLength={2} maxLength={100} placeholder="Ex: Enfermeiro Chefe" />
            <p className="text-xs text-textMuted mt-1">É o nome que a equipe vai ver ao receber este perfil.</p>
          </div>
          <div>
            <label htmlFor="perfil-descricao" className="text-xs text-textMuted font-medium">Descrição</label>
            <textarea id="perfil-descricao" className="input mt-1 min-h-[80px] resize-y" value={form.descricao} onChange={e => setForm({ ...form, descricao: e.target.value })} placeholder="Descreva as responsabilidades deste perfil..." />
          </div>

          <p className="text-xs text-textMuted">Depois de criar, você escolhe o que o perfil pode ver e fazer em cada módulo.</p>

          {msg && <div className="text-sm text-danger bg-critico-soft border border-critico/30 p-3 rounded-xl">{msg}</div>}

          <div className="flex gap-3">
            <button type="button" onClick={handleClose} className="btn-secondary flex-1">Cancelar</button>
            <button type="submit" className="btn-primary flex-1" disabled={saving}>
              {saving ? 'Criando...' : 'Criar perfil'}
            </button>
          </div>
        </form>
      ) : (
        <div className="space-y-4">
          <div className="p-3 rounded-xl bg-muted border border-border">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm font-semibold text-textMain">{nomeDoPerfil(createdPerfil)}</p>
              {sistema && <Badge variant="brand">Perfil do sistema</Badge>}
              {!sistema && atuais.status === 'ok' && atuais.dados.perfil_padrao && <Badge>Perfil padrão</Badge>}
            </div>
            {descricaoDoPerfil(createdPerfil) && <p className="text-xs text-textMuted mt-1">{descricaoDoPerfil(createdPerfil)}</p>}
          </div>

          <div>
            <h4 className="text-sm font-semibold text-textMain mb-2">O que este perfil pode ver e fazer</h4>

            {atuais.status === 'carregando' && <p className="text-sm text-textMuted" role="status">Carregando as permissões atuais…</p>}
            {atuais.status === 'erro' && (
              <Alert variant="error" title="Não foi possível carregar as permissões atuais">
                Para não alterar o perfil sem saber o que ele tem hoje, a edição fica indisponível. Tente abrir novamente.
              </Alert>
            )}
            {atuais.status === 'ok' && !podeEditar && (
              <div className="space-y-3">
                {sistema && (
                  <Alert variant="info" title="Gestor / Administrador da ILPI">
                    Este perfil tem acesso a tudo o que está disponível no sistema e não é editado aqui, para a instituição nunca ficar sem quem a administre.
                  </Alert>
                )}
                {!sistema && !atuais.dados.editavel && (
                  <Alert variant="warning" title="Edição indisponível nesta tela">
                    Este perfil tem permissões de módulos que não são geridos aqui ({[...new Set(atuais.dados.permissoes.filter(p => !p.editavel).map(p => rotuloModulo(moduloDaChave(p.chave))))].join(', ')}). Salvar por esta tela as removeria.
                  </Alert>
                )}
                <ListaSomenteLeitura dados={atuais.dados} />
              </div>
            )}

            {podeEditar && (
              <>
                <p className="text-xs text-textMuted mb-3">
                  {atuais.status === 'ok' ? 'Marcadas: o que este perfil pode fazer hoje. ' : 'Marque o que este perfil poderá ver e fazer. '}
                  As permissões com o selo <strong>Clínica</strong> registram atos assistenciais e pedem confirmação.
                </p>
                <div className="space-y-5">
                  {areas.map(area => (
                    <AreaEditavel key={area.id} area={area} selecionadas={selectedPermissoes} onToggle={togglePermissao} onModulo={marcarModulo} />
                  ))}
                </div>
              </>
            )}
          </div>

          {podeEditar && atuais.status === 'ok' && !semMudanca && (
            <p className="text-xs text-textMain" role="status">
              Ao salvar: {adicionadas.length > 0 && <strong className="text-primary">+{adicionadas.length} concedida(s)</strong>}
              {adicionadas.length > 0 && removidas.length > 0 && ' · '}
              {removidas.length > 0 && <strong className="text-critico-texto">−{removidas.length} retirada(s)</strong>}
            </p>
          )}

          {confirmandoClinicas && (
            <Alert variant="warning" title="Confirme as permissões clínicas">
              <p>Você está concedendo a este perfil atos assistenciais:</p>
              <ul className="mt-1 list-disc pl-5">
                {clinicasNovas.map(chave => {
                  const item = porChave.get(chave)
                  return <li key={chave}>{rotuloModulo(moduloDaChave(chave))}: {item?.descricao || item?.acao}</li>
                })}
              </ul>
              <p className="mt-1">Conceda só a quem exerce essa função na rotina da ILPI.</p>
            </Alert>
          )}

          {msg && <div className="text-sm text-danger bg-critico-soft border border-critico/30 p-3 rounded-xl">{msg}</div>}

          <div className="flex gap-3">
            <button type="button" onClick={confirmandoClinicas ? () => setConfirmandoClinicas(false) : handleClose} className="btn-secondary flex-1">
              {confirmandoClinicas ? 'Voltar' : podeEditar ? 'Cancelar' : 'Fechar'}
            </button>
            {podeEditar && (
              <button onClick={handleSavePermissoes} className="btn-primary flex-1" disabled={saving || semMudanca}>
                {saving ? 'Salvando...' : confirmandoClinicas ? 'Confirmar e salvar' : 'Salvar permissões'}
              </button>
            )}
          </div>
        </div>
      )}
    </Modal>
  )
}

function AreaEditavel({ area, selecionadas, onToggle, onModulo }: {
  area: GrupoArea
  selecionadas: Set<string>
  onToggle: (chave: string) => void
  onModulo: (grupo: GrupoModulo, marcar: boolean) => void
}) {
  return (
    <section aria-labelledby={`area-${area.id}`} className="space-y-2">
      <div>
        <h5 id={`area-${area.id}`} className="text-sm font-semibold text-textMain">{area.label}</h5>
        <p className="text-xs text-textMuted">{area.descricao}</p>
      </div>
      {area.modulos.map(grupo => {
        const marcadas = grupo.itens.filter(i => selecionadas.has(i.chave)).length
        const todas = marcadas === grupo.itens.length
        return (
          <div key={grupo.modulo} className="border border-border rounded-xl overflow-hidden">
            <div className="flex items-center justify-between gap-2 px-3 py-2 bg-muted border-b border-border">
              <span className="text-xs font-semibold text-textMain">{grupo.label}</span>
              <span className="flex items-center gap-2">
                <span className="text-xs text-textMuted">{marcadas} de {grupo.itens.length}</span>
                {grupo.itens.length > 1 && (
                  <button type="button" onClick={() => onModulo(grupo, !todas)}
                    className="text-xs text-primary underline-offset-2 hover:underline min-h-[32px] px-1"
                    aria-label={`${todas ? 'Limpar' : 'Marcar tudo'} em ${grupo.label}`}>
                    {todas ? 'Limpar' : 'Marcar tudo'}
                  </button>
                )}
              </span>
            </div>
            <div className="p-2 space-y-1">
              {grupo.itens.map(p => (
                <label key={p.chave} className="flex items-start gap-2 p-2 rounded-lg hover:bg-muted cursor-pointer min-h-[44px]">
                  <input
                    type="checkbox"
                    checked={selecionadas.has(p.chave)}
                    onChange={() => onToggle(p.chave)}
                    className="mt-0.5 w-4 h-4 shrink-0 rounded border-input text-primary focus:ring-primary"
                  />
                  <span className="min-w-0">
                    <span className="flex flex-wrap items-center gap-1.5">
                      <span className="text-sm text-textMain">{p.label}</span>
                      {p.clinica && <Badge variant="warning">Clínica</Badge>}
                    </span>
                    {p.descricao && <span className="block text-xs text-textMuted">{p.descricao}</span>}
                  </span>
                </label>
              ))}
            </div>
          </div>
        )
      })}
    </section>
  )
}

/** O que o perfil pode fazer, por área e módulo, sem controles de edição. */
export function ListaSomenteLeitura({ dados }: { dados: PerfilPermissoes }) {
  if (dados.permissoes.length === 0) return <p className="text-sm text-textMuted">Este perfil ainda não tem nenhuma permissão.</p>
  const areas = agruparPorArea(dados.permissoes)
  return (
    <div className="space-y-3">
      {areas.map(area => (
        <section key={area.id} aria-label={area.label} className="space-y-2">
          <h5 className="text-xs font-semibold uppercase tracking-wide text-textMuted">{area.label}</h5>
          <dl className="space-y-2">
            {area.modulos.map(grupo => (
              <div key={grupo.modulo} className="rounded-lg border border-border px-3 py-2">
                <dt className="text-xs font-semibold text-textMain">{grupo.label}</dt>
                <dd className="mt-1 flex flex-wrap gap-1.5">
                  {grupo.itens.map(p => (
                    <span key={p.chave} title={p.descricao || undefined} className="rounded-full bg-muted px-2 py-1 text-xs text-textMain">{p.label}</span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  )
}
