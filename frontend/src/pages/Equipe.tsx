import { useEffect, useCallback, useState } from 'react'
import { useAberturaPorParametro } from '../hooks/useAberturaPorParametro'
import { ShieldCheck, UsersRound } from 'lucide-react'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { Alert, Badge } from '../components/ui/feedback'
import { PERFIL_SISTEMA, descricaoDoPerfil, ehPerfilPadrao, nomeDoPerfil } from '../lib/catalogoPermissoes'
import { EmptyState, AcessoNegado } from '../components/ui/states'
import { useEquipe } from '../hooks/useEquipe'
import type { Tab } from '../hooks/useEquipe'
import type { Funcionario, User, Perfil } from '../types/equipe'
import { FuncionarioCard } from '../components/equipe/FuncionarioCard'
import { FuncionarioFormModal } from '../components/equipe/FuncionarioFormModal'
import { ConcederAcessoModal } from '../components/equipe/ConcederAcessoModal'
import { VincularUsuarioModal } from '../components/equipe/VincularUsuarioModal'
import { RevogarAcessoModal } from '../components/equipe/RevogarAcessoModal'
import { InativarFuncionarioModal } from '../components/equipe/InativarFuncionarioModal'
import { UsuariosSection } from '../components/equipe/UsuariosSection'
import { PerfilFormModal } from '../components/equipe/PerfilFormModal'

function useModalState<T>(initial: T) {
  const [isOpen, setIsOpen] = useState(false)
  const [data, setData] = useState<T>(initial)

  function open(value: T) {
    setData(value)
    setIsOpen(true)
  }

  function close() {
    setIsOpen(false)
    setData(initial)
  }

  return { isOpen, data, open, close }
}

const situacaoFilters = [
  { value: null, label: 'Todos' },
  { value: 'ativo', label: 'Ativos' },
  { value: 'afastado', label: 'Afastados' },
  { value: 'inativo', label: 'Inativos' },
] as const

// UX-10 (#98): cada aba só aparece para quem o backend deixaria consultar.
const tabConfig: { key: Tab; label: string; permissao: string }[] = [
  { key: 'funcionarios', label: 'Funcionários', permissao: 'funcionarios:ler' },
  { key: 'usuarios', label: 'Usuários', permissao: 'usuarios:ler' },
  { key: 'perfis', label: 'Perfis', permissao: 'perfis:ler' },
]

export function Equipe() {
  const {
    loading, funcionariosProntos, error, tab, situacaoFilter, searchQuery,
    filteredFuncionarios, perfis, permissoes, funcionarios, usuarios,
    setTab, setSituacaoFilter, setSearchQuery, clearError,
    loadFuncionarios, loadUsuarios, recarregarUsuarios, loadPerfis, loadPermissoes,
    createFuncionario, updateFuncionario, inativarFuncionario,
    vincularUsuario,
    updateUsuario, resetPassword, revogarAcesso,
    createPerfil, updatePerfilPermissoes,
  } = useEquipe()
  const { pode, status } = usePermissoesOuPadrao()
  const abas = tabConfig.filter(t => pode(t.permissao))
  // Sem nenhuma aba permitida (só se chega por URL: o menu esconde a Equipe),
  // a tela explica o bloqueio em vez de mostrar erro e "nenhum funcionário".
  const semAcesso = status !== 'carregando' && abas.length === 0
  useEffect(() => {
    const permitidas = tabConfig.filter(t => pode(t.permissao))
    if (permitidas.length > 0 && !permitidas.some(t => t.key === tab)) setTab(permitidas[0].key)
  }, [pode, tab, setTab])

  const loadData = useCallback(async () => {
    if (status === 'carregando' || semAcesso) return
    // Aba Funcionários precisa de perfis (seletores de concessão) e usuários
    // (vincular existente, revogar pelo card) além dos funcionários.
    // Perfis e usuários são auxiliares aqui: só consulta o que a sessão pode ler.
    if (tab === 'funcionarios') await Promise.all([loadFuncionarios(situacaoFilter), pode('perfis:ler') && loadPerfis(), pode('usuarios:ler') && loadUsuarios()])
    else if (tab === 'usuarios') await loadUsuarios()
    else if (tab === 'perfis') {
      await Promise.all([loadPerfis(), loadPermissoes()])
    }
  }, [tab, situacaoFilter, loadFuncionarios, loadUsuarios, loadPerfis, loadPermissoes, pode, status, semAcesso])

  useEffect(() => { loadData() }, [loadData])

  const formModal = useModalState<Funcionario | null>(null)
  // UX-11: `?novo=1` (ação rápida do Início) abre o cadastro de funcionário.
  const [novoPorLink, setNovoPorLink] = useAberturaPorParametro('novo', pode('funcionarios:criar'))
  useEffect(() => { if (novoPorLink) formModal.open(null) }, [novoPorLink]) // eslint-disable-line react-hooks/exhaustive-deps
  const concederAcessoModal = useModalState<Funcionario | null>(null)
  const vincularModal = useModalState<Funcionario | null>(null)
  const revogarModal = useModalState<{ funcionario: Funcionario; usuario: User } | null>(null)
  const inativarModal = useModalState<Funcionario | null>(null)
  const perfilModal = useModalState<Perfil | null>(null)

  function handleEditFuncionario(f: Funcionario) {
    formModal.open(f)
  }

  function handleConcederAcesso(f: Funcionario) {
    concederAcessoModal.open(f)
  }

  function handleRevogarAcessoFromCard(f: Funcionario) {
    const u = usuarios.find(u => u.id === f.usuario_id)
    if (u) revogarModal.open({ funcionario: f, usuario: u })
  }

  function handleInativar(f: Funcionario) {
    inativarModal.open(f)
  }

  if (semAcesso) return <AcessoNegado oque="a equipe" />

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-titulo-tela text-brand-ink">Equipe</h1>
          <p className="text-muted-foreground text-sm">Funcionários, usuários e acessos da instituição — quem pode fazer o quê</p>
        </div>
        <div className="flex gap-2">
          {(tab === 'funcionarios' || tab === 'usuarios') && pode('funcionarios:criar') && (
            <button onClick={() => formModal.open(null)} className="btn-primary">+ Novo funcionário</button>
          )}
          {tab === 'perfis' && pode('perfis:criar') && (
            <button onClick={() => perfilModal.open(null)} className="btn-primary">+ Novo perfil</button>
          )}
        </div>
      </div>

      <div className="flex gap-1 bg-muted rounded-xl p-1 overflow-x-auto">
        {abas.map(t => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`flex-1 min-w-0 px-2 sm:px-4 py-3 rounded-lg text-[13px] sm:text-sm font-medium transition min-h-[44px] whitespace-nowrap ${
              tab === t.key
                ? 'bg-card text-primary shadow-xs'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            {t.label}
            {t.key === 'funcionarios' && (
              <span className="ml-1 text-xs opacity-60 hidden min-[420px]:inline">({funcionarios.length})</span>
            )}
            {t.key === 'usuarios' && (
              <span className="ml-1 text-xs opacity-60 hidden min-[420px]:inline">({usuarios.length})</span>
            )}
          </button>
        ))}
      </div>

      <div className="card p-3 space-y-3">
        <input
          className="input"
          placeholder={tab === 'funcionarios' ? 'Buscar por nome, CPF, e-mail ou profissão...' : 'Buscar por nome ou e-mail...'}
          value={searchQuery}
          onChange={e => setSearchQuery(e.target.value)}
        />
        {tab === 'funcionarios' && (
          <div className="flex gap-2 overflow-x-auto pb-1">
            {situacaoFilters.map(f => (
              <button
                key={f.label}
                onClick={() => setSituacaoFilter(f.value)}
                className={`px-3 py-2 rounded-lg text-xs font-medium whitespace-nowrap transition min-h-[44px] ${
                  situacaoFilter === f.value
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-muted text-muted-foreground hover:bg-secondary'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <Alert variant="error">
          <p className="font-medium">{error}</p>
          <button onClick={clearError} className="mt-1 min-h-[32px] text-xs underline">Dispensar</button>
        </Alert>
      )}

      {(loading || (tab === 'funcionarios' && !funcionariosProntos && !error)) && tab !== 'perfis' && (
        <div className="space-y-3">
          {[1, 2, 3].map(i => (
            <div key={i} className="card animate-pulse">
              <div className="flex gap-3">
                <div className="w-11 h-11 rounded-full bg-secondary" />
                <div className="flex-1 space-y-2">
                  <div className="h-4 bg-secondary rounded w-1/3" />
                  <div className="h-3 bg-muted rounded w-1/2" />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === 'funcionarios' && !loading && funcionariosProntos && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {filteredFuncionarios.map(f => (
            <FuncionarioCard
              key={f.id}
              funcionario={f}
              onEdit={handleEditFuncionario}
              onConcederAcesso={handleConcederAcesso}
              onVincular={(func) => vincularModal.open(func)}
              onRevogarAcesso={handleRevogarAcessoFromCard}
              onInativar={handleInativar}
            />
          ))}
          {/* Falha de consulta não vira "nenhum funcionário". */}
          {filteredFuncionarios.length === 0 && !error && (
            <div className="col-span-full">
              <EmptyState icon={UsersRound} title="Nenhum funcionário encontrado" description="Cadastre o primeiro funcionário ou ajuste os filtros." />
            </div>
          )}
        </div>
      )}

      {tab === 'usuarios' && !loading && (
        <UsuariosSection
          usuarios={usuarios}
          funcionarios={funcionarios}
          perfis={perfis}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          loading={loading}
          onEditUser={async (u) => { await updateUsuario(u.id, { nome: u.nome }) }}
          onResetPassword={resetPassword}
          onRevogarAcesso={(u) => {
            const f = funcionarios.find(f => f.usuario_id === u.id)
            if (f) revogarModal.open({ funcionario: f, usuario: u })
          }}
        />
      )}

      {tab === 'perfis' && !loading && (
        <div className="space-y-4">
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {perfis.map(p => (
              <div key={p.id} className="card hover:shadow-cardHover transition min-w-0">
                <div className="flex items-start justify-between">
                  <div className="min-w-0">
                    <div className="font-semibold text-textMain">{nomeDoPerfil(p)}</div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {p.chave === PERFIL_SISTEMA ? <Badge variant="brand">Perfil do sistema</Badge>
                        : ehPerfilPadrao(p.chave) ? <Badge>Perfil padrão</Badge> : <Badge>Personalizado</Badge>}
                    </div>
                  </div>
                  <span className={p.situacao === 'ativo' ? 'badge-success' : 'badge-danger'}>
                    {p.situacao === 'ativo' ? 'Ativo' : 'Inativo'}
                  </span>
                </div>
                {descricaoDoPerfil(p) && (
                  <p className="text-xs text-textMuted mt-2 line-clamp-2">{descricaoDoPerfil(p)}</p>
                )}
                <div className="mt-3 flex gap-2">
                  <button
                    onClick={() => perfilModal.open(p)}
                    className="text-xs px-3 py-2 rounded-lg border border-border hover:bg-muted text-textMuted min-h-[44px] min-w-[44px] flex items-center justify-center gap-1.5"
                  >
                    <ShieldCheck className="size-3.5" aria-hidden="true" />
                    {pode('perfis:atribuir_permissao') && p.chave !== PERFIL_SISTEMA ? 'Ver e editar permissões' : 'Ver permissões'}
                  </button>
                </div>
              </div>
            ))}
            {perfis.length === 0 && (
              <div className="col-span-full">
                <EmptyState icon={ShieldCheck} title="Nenhum perfil encontrado" description="Crie o primeiro perfil institucional." />
              </div>
            )}
          </div>

          <Alert variant="info" title="Perfis definem o que cada usuário pode fazer">
            <p>Toda instituição já vem com os perfis padrão de cada função. Abra um perfil para ver e ajustar, por área e módulo, o que ele pode ver e fazer.</p>
            <p>O Gestor / Administrador da ILPI tem acesso a tudo e não é editado. Ninguém concede a outro perfil uma permissão que não tem.</p>
          </Alert>
        </div>
      )}

      <FuncionarioFormModal
        open={formModal.isOpen}
        onClose={() => { formModal.close(); setNovoPorLink(false) }}
        funcionario={formModal.data}
        perfis={perfis}
        usuario={usuarios.find(u => u.id === formModal.data?.usuario_id) ?? null}
        podeCategoria={pode('funcionarios:atualizar')}
        podePerfil={pode('usuarios:atribuir_perfil')}
        aoTrocarPerfil={() => { if (pode('usuarios:ler')) loadUsuarios() }}
        onSubmit={async (data) => {
          if (formModal.data) {
            const result = await updateFuncionario(formModal.data.id, data)
            return result
          }
          const result = await createFuncionario(data as any)
          // E3.1 (D8): funcionário criado com acesso entra no contador de Usuários.
          if (result?.usuario_id && pode('usuarios:ler')) void recarregarUsuarios()
          return result
        }}
      />

      <ConcederAcessoModal
        open={concederAcessoModal.isOpen}
        onClose={concederAcessoModal.close}
        funcionario={concederAcessoModal.data}
        perfis={perfis}
        onSuccess={() => {
          loadFuncionarios(situacaoFilter)
          loadUsuarios()
        }}
      />

      <VincularUsuarioModal
        open={vincularModal.isOpen}
        onClose={vincularModal.close}
        funcionario={vincularModal.data}
        usuarios={usuarios}
        onConfirm={vincularUsuario}
      />

      <RevogarAcessoModal
        open={revogarModal.isOpen}
        onClose={revogarModal.close}
        funcionario={revogarModal.data?.funcionario || null}
        usuario={revogarModal.data?.usuario || null}
        onConfirm={async (userId) => {
          await revogarAcesso(userId)
          await loadFuncionarios(situacaoFilter)
          if (pode('usuarios:ler')) void recarregarUsuarios()
        }}
      />

      <InativarFuncionarioModal
        open={inativarModal.isOpen}
        onClose={inativarModal.close}
        funcionario={inativarModal.data}
        onConfirm={inativarFuncionario}
      />

      <PerfilFormModal
        open={perfilModal.isOpen}
        onClose={perfilModal.close}
        perfil={perfilModal.data}
        permissoes={permissoes}
        allPerfis={perfis}
        onSubmitPerfil={createPerfil}
        onSubmitPermissoes={updatePerfilPermissoes}
        somenteLeitura={!pode('perfis:atribuir_permissao')}
      />
    </div>
  )
}
