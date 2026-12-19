import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { TriangleAlert } from 'lucide-react'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { formatDateTime, mensagemDeErro } from '../services/api'
// `GET /residentes/` já tem um consumidor tipado; duplicar a função criaria uma
// segunda declaração da mesma chamada.
import { encerrarIntercorrencia, getResidentesResumo, type ResidenteResumo } from '../services/plantao'
import {
  INTERCORRENCIAS_LIMIT_PADRAO,
  estornarIntercorrencia,
  getIntercorrencias,
  rotuloSituacao,
  rotuloTipo,
  situacaoForaDoContrato,
  type Gravidade,
  type Intercorrencia,
} from '../services/intercorrencias'
import { RegistrarIntercorrenciaModal } from '../components/intercorrencias/RegistrarIntercorrenciaModal'
import { Badge } from '../components/ui/feedback'
import { AvisoEstornado, EstornarRegistro } from '../components/registro/EstornarRegistro'
import { CamposSubstitutoIntercorrencia } from '../components/registro/CamposSubstituto'
import { CATEGORIAS, ehCategoria, rotuloCategoria, type IntercorrenciaDados } from '../services/intercorrencias'

const TODOS = ''

const BADGE_GRAVIDADE: Record<Gravidade, string> = {
  leve: 'badge-success',
  moderada: 'badge-warning',
  grave: 'badge-danger',
}

const ROTULO_GRAVIDADE: Record<Gravidade, string> = {
  leve: 'Leve',
  moderada: 'Moderada',
  grave: 'Grave',
}

// Registro legado sem gravidade (ou com texto fora do conjunto atual) recebe
// selo neutro: nenhuma cor de gravidade é atribuída a valor não registrado.
const ehGravidade = (valor: string | null): valor is Gravidade =>
  valor !== null && Object.prototype.hasOwnProperty.call(ROTULO_GRAVIDADE, valor)

/** E5.7: quanto tempo a intercorrência está aberta, em palavras curtas. */
function tempoAberta(ocorridoEm: string, agora: number = Date.now()): string {
  const min = Math.max(0, Math.floor((agora - new Date(ocorridoEm).getTime()) / 60000))
  if (min < 60) return `${min} min`
  const h = Math.floor(min / 60)
  if (h < 48) return `${h} h`
  return `${Math.floor(h / 24)} dias`
}

export function Intercorrencias() {
  const { pode } = usePermissoesOuPadrao()
  const [registros, setRegistros] = useState<Intercorrencia[]>([])
  const [carregando, setCarregando] = useState(true)
  // `erro` separado de lista vazia: sem essa distinção um 403 viraria
  // "nenhuma intercorrência" para quem não tem permissão de leitura.
  const [erro, setErro] = useState('')

  const [params, setParams] = useSearchParams()
  const [residentes, setResidentes] = useState<ResidenteResumo[]>([])
  const [erroResidentes, setErroResidentes] = useState(false)
  // M5 (#177): `?residente=` chega filtrado e `?id=` destaca o registro (destino dos alertas).
  const [residenteId, setResidenteId] = useState<string>(() => params.get('residente') || TODOS)
  // #438: filtro pela categoria (064), no servidor.
  const [categoria, setCategoria] = useState<string>(TODOS)
  const destacado = params.get('id')
  useEffect(() => {
    if (destacado && registros.some(r => r.id === destacado)) {
      document.getElementById(`intercorrencia-${destacado}`)?.scrollIntoView?.({ block: 'center' })
    }
  }, [destacado, registros])

  const [modalAberto, setModalAberto] = useState(() => params.get('registrar') === '1')
  // UX-11 (#101): `?registrar=1` (ações rápidas do Início) abre o registro
  // direto; ao fechar, o parâmetro sai para não reabrir ao recarregar.
  useEffect(() => {
    if (!modalAberto && params.has('registrar')) {
      const p = new URLSearchParams(params)
      p.delete('registrar')
      setParams(p, { replace: true })
    }
  }, [modalAberto, params, setParams])
  const [sucesso, setSucesso] = useState('')
  // #339: id do card com o formulário de estorno aberto (um por vez).
  const [estornando, setEstornando] = useState<string | null>(null)
  // Pós-QA E5.7: abrir, acompanhar e encerrar na mesma tela (antes só no Meu Plantão).
  const [encerrando, setEncerrando] = useState<string | null>(null)
  const [desfecho, setDesfecho] = useState('')
  const [enviandoDesfecho, setEnviandoDesfecho] = useState(false)
  const [erroDesfecho, setErroDesfecho] = useState('')

  async function encerrar(registro: Intercorrencia) {
    if (!desfecho.trim()) {
      setErroDesfecho('Informe o desfecho da intercorrência.')
      return
    }
    setEnviandoDesfecho(true)
    setErroDesfecho('')
    try {
      await encerrarIntercorrencia(registro.id, desfecho.trim())
      setEncerrando(null)
      setDesfecho('')
      setSucesso('Intercorrência encerrada.')
      carregar(residenteId, categoria)
    } catch (e) {
      setErroDesfecho(mensagemDeErro(e, 'Não foi possível encerrar a intercorrência.'))
    } finally {
      setEnviandoDesfecho(false)
    }
  }
  // O token não carrega permissões e nenhum endpoint expõe as chaves efetivas,
  // então a tela só descobre a incapacidade pela resposta do backend. Depois do
  // primeiro 403 a ação deixa de ser oferecida.
  const [semPermissaoCriar, setSemPermissaoCriar] = useState(false)

  const carregar = useCallback(async (alvo: string, cat: string = TODOS) => {
    setCarregando(true)
    try {
      const data = await getIntercorrencias({
        ...(alvo ? { residente_id: alvo } : {}),
        ...(ehCategoria(cat) ? { categoria: cat } : {}),
      })
      setRegistros(data)
      setErro('')
    } catch (e) {
      // A lista é zerada junto com o erro para não exibir dado obsoleto ao lado
      // de uma mensagem de falha.
      setRegistros([])
      setErro(mensagemDeErro(e, 'Não foi possível carregar as intercorrências.'))
    } finally {
      setCarregando(false)
    }
  }, [])

  useEffect(() => { carregar(residenteId, categoria) }, [carregar, residenteId, categoria])

  useEffect(() => {
    getResidentesResumo()
      .then(lista => { setResidentes(lista); setErroResidentes(false) })
      .catch(() => { setResidentes([]); setErroResidentes(true) })
  }, [])

  const nomes = useMemo(
    () => Object.fromEntries(residentes.map(r => [r.id, r.nome])),
    [residentes],
  )

  function aoRegistrar() {
    setModalAberto(false)
    setSucesso('Intercorrência registrada.')
    carregar(residenteId, categoria)
  }

  const residenteSelecionado = residentes.find(r => r.id === residenteId) ?? null
  // #339: estornada não vale como atual; o backend também a tira do plantão e dos alertas.
  const abertas = registros.filter(r => r.situacao === 'aberta' && !r.estornado_em).length

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-titulo-tela text-brand-ink">Intercorrências</h1>
          <p className="text-textMuted text-sm">Eventos relevantes com gravidade, SBAR e providências</p>
        </div>
        {/* UX-05: só para quem pode registrar; o 403 segue como defesa. */}
        {pode('intercorrencias:criar') && !semPermissaoCriar && (
          <button onClick={() => { setSucesso(''); setModalAberto(true) }} className="btn-alerta">
            + Registrar intercorrência
          </button>
        )}
      </div>

      {semPermissaoCriar && (
        <div className="card border-l-4 border-l-warning py-3">
          <span className="text-sm text-textMuted">
            Seu perfil não permite registrar intercorrências. A consulta continua disponível.
          </span>
        </div>
      )}

      <div className="card p-3 flex flex-col sm:flex-row sm:items-center gap-3">
        <label className="text-sm font-medium whitespace-nowrap" htmlFor="int-filtro-residente">Residente</label>
        <select
          id="int-filtro-residente"
          className="input sm:flex-1"
          value={residenteId}
          onChange={e => {
            setSucesso('')
            setResidenteId(e.target.value)
            if (params.has('residente') || params.has('id')) {
              const p = new URLSearchParams(params)
              p.delete('residente'); p.delete('id')
              setParams(p, { replace: true })
            }
          }}
        >
          <option value={TODOS}>Todos os residentes</option>
          {residentes.map(r => (
            <option key={r.id} value={r.id}>{r.nome}</option>
          ))}
        </select>
        {residenteId !== TODOS && (
          <Link to={`/residentes/${residenteId}`} className="btn-secondary text-sm whitespace-nowrap text-center">
            Abrir prontuário
          </Link>
        )}
        <label className="text-sm font-medium whitespace-nowrap" htmlFor="int-filtro-categoria">Categoria</label>
        <select id="int-filtro-categoria" className="input sm:w-56" value={categoria}
          onChange={e => { setSucesso(''); setCategoria(e.target.value) }}>
          <option value={TODOS}>Todas as categorias</option>
          {CATEGORIAS.map(c => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
      </div>

      {erroResidentes && (
        <div className="card border-l-4 border-l-warning py-3">
          <span className="text-sm text-textMuted">
            Não foi possível carregar a lista de residentes. Os registros aparecem pelo identificador.
          </span>
        </div>
      )}

      {sucesso && (
        <div role="status" className="card border-l-4 border-l-success py-3">
          <span className="text-sm font-medium text-success">{sucesso}</span>
        </div>
      )}

      {abertas > 0 && !erro && !carregando && (
        <div className="card border-l-4 border-l-warning py-3">
          <span className="text-sm font-medium text-warning">
            <TriangleAlert className="mr-1 inline size-4 align-text-bottom" aria-hidden="true" />{abertas} {abertas === 1 ? 'intercorrência aberta' : 'intercorrências abertas'}{pode('intercorrencias:atualizar') ? ' — encerre aqui mesmo, informando o desfecho' : ''}
          </span>
        </div>
      )}

      {registros.length >= INTERCORRENCIAS_LIMIT_PADRAO && !erro && (
        <div className="card border-l-4 border-l-warning py-3">
          <span className="text-sm text-textMuted">
            Exibindo as {INTERCORRENCIAS_LIMIT_PADRAO} mais recentes. Pode haver mais no histórico.
          </span>
        </div>
      )}

      {carregando ? (
        <div role="status" aria-live="polite" className="card py-16 text-center text-textMuted">
          Carregando intercorrências…
        </div>
      ) : erro ? (
        <div className="card py-10 text-center" role="alert">
          <TriangleAlert className="mx-auto mb-3 size-7 text-alerta-forte" aria-hidden="true" />
          <p className="text-sm text-danger font-medium">{erro}</p>
          <button onClick={() => carregar(residenteId, categoria)} className="btn-primary mt-4 inline-flex">Tentar novamente</button>
        </div>
      ) : registros.length === 0 ? (
        <div className="card py-16 text-center text-textMuted">
          <p className="font-medium">Nenhuma intercorrência registrada</p>
          <p className="text-sm mt-1">
            {residenteId === TODOS
              ? 'Registre a primeira para começar o histórico.'
              : 'Este residente ainda não tem intercorrência registrada.'}
          </p>
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {registros.map(registro => {
            // Registro legado com situação fora do contrato: nunca aparece como
            // encerrado, nem conta como aberto (#110).
            const foraDoContrato = situacaoForaDoContrato(registro.situacao)
            const estornada = Boolean(registro.estornado_em)
            return (
            <article
              key={registro.id}
              id={`intercorrencia-${registro.id}`}
              aria-current={registro.id === destacado ? 'true' : undefined}
              className={`card min-w-0 border-l-4 ${registro.id === destacado ? 'ring-2 ring-primary ' : ''}${
                estornada ? 'border-l-border opacity-80'
                  : registro.situacao === 'aberta' ? 'border-l-warning' : foraDoContrato ? 'border-l-border' : 'border-l-success'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-semibold truncate">{nomes[registro.residente_id] || registro.residente_id}</div>
                  <div className="text-xs text-textMuted">{formatDateTime(registro.ocorrido_em)}</div>
                </div>
                {ehGravidade(registro.gravidade) ? (
                  <span className={BADGE_GRAVIDADE[registro.gravidade]}>
                    {ROTULO_GRAVIDADE[registro.gravidade]}
                  </span>
                ) : (
                  <Badge variant="neutral">
                    {registro.gravidade?.trim() || 'Gravidade não informada'}
                  </Badge>
                )}
              </div>

              <p className="mt-3 font-medium wrap-break-word">
                <Badge variant="neutral">{rotuloCategoria(registro.categoria)}</Badge>{' '}
                {rotuloTipo(registro.tipo)}
              </p>

              {registro.sbar_situacao && (
                <p className="mt-2 text-sm text-textMuted wrap-break-word">{registro.sbar_situacao}</p>
              )}
              {registro.providencia && (
                <p className="mt-2 text-sm text-textMuted wrap-break-word">
                  <span className="font-medium text-textMain">Providência:</span> {registro.providencia}
                </p>
              )}
              {registro.desfecho && (
                <p className="mt-2 text-sm text-textMuted wrap-break-word">
                  <span className="font-medium text-textMain">Desfecho:</span> {registro.desfecho}
                </p>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-textMuted">
                {foraDoContrato ? (
                  <Badge variant="neutral">{rotuloSituacao(registro.situacao)}</Badge>
                ) : (
                  <span className={registro.situacao === 'aberta' ? 'badge-warning' : 'badge-success'}>
                    {rotuloSituacao(registro.situacao)}
                  </span>
                )}
                <span>Registrado por {registro.responsavel || '—'}</span>
                {registro.situacao === 'aberta' && !estornada && registro.ocorrido_em && <span>· aberta há {tempoAberta(registro.ocorrido_em)}</span>}
              </div>
              {foraDoContrato && (
                <p className="mt-2 text-xs text-textMuted">
                  Registro antigo com situação fora do padrão atual: não entra no plantão nem nos alertas.
                </p>
              )}
              {estornada ? (
                <div className="mt-3">
                  <AvisoEstornado estornadoEm={registro.estornado_em} motivo={registro.motivo_estorno} por={registro.estornado_por_nome} formatar={formatDateTime} />
                </div>
              ) : estornando === registro.id ? (
                <div className="mt-3">
                  <EstornarRegistro
                    id={`intercorrencia-estorno-${registro.id}`}
                    rotulo="a intercorrência"
                    estornar={(motivo, sub) => estornarIntercorrencia(registro.id, motivo, sub as IntercorrenciaDados | undefined)}
                    aoEstornar={comSub => {
                      setEstornando(null)
                      setSucesso(comSub ? 'Intercorrência estornada e versão correta registrada.' : 'Intercorrência estornada.')
                      carregar(residenteId, categoria)
                    }}
                    substituto={{
                      rotulo: 'a intercorrência correta',
                      campos: aoMudar => <CamposSubstitutoIntercorrencia id={`intercorrencia-sub-${registro.id}`} registro={registro} aoMudar={aoMudar} />,
                    }}
                    aoCancelar={() => setEstornando(null)}
                  />
                </div>
              ) : encerrando === registro.id ? (
                <div className="mt-3 space-y-2">
                  <label htmlFor={`desfecho-${registro.id}`} className="block text-sm font-medium">Desfecho</label>
                  <textarea id={`desfecho-${registro.id}`} rows={3} value={desfecho} maxLength={2000}
                    onChange={e => setDesfecho(e.target.value)}
                    className="block w-full rounded-md border border-border bg-card px-3 py-2 text-sm" />
                  {erroDesfecho && <p role="alert" className="text-sm text-danger">{erroDesfecho}</p>}
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className="btn-primary min-h-[44px] text-sm" disabled={enviandoDesfecho}
                      onClick={() => encerrar(registro)}>
                      {enviandoDesfecho ? 'Encerrando…' : 'Confirmar encerramento'}
                    </button>
                    <button type="button" className="btn-secondary min-h-[44px] text-sm" disabled={enviandoDesfecho}
                      onClick={() => { setEncerrando(null); setErroDesfecho('') }}>
                      Cancelar
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-3 flex flex-wrap gap-2">
                  {registro.situacao === 'aberta' && pode('intercorrencias:atualizar') && (
                    // O backend continua a autoridade (403 sem a chave).
                    <button type="button" className="btn-primary min-h-[44px] text-sm"
                      onClick={() => { setSucesso(''); setDesfecho(''); setErroDesfecho(''); setEstornando(null); setEncerrando(registro.id) }}>
                      Encerrar
                    </button>
                  )}
                  {pode('intercorrencias:corrigir') && (
                    <button type="button" className="btn-secondary min-h-[44px] text-sm"
                      onClick={() => { setSucesso(''); setEncerrando(null); setEstornando(registro.id) }}>
                      Estornar
                    </button>
                  )}
                </div>
              )}
            </article>
            )
          })}
        </div>
      )}

      <RegistrarIntercorrenciaModal
        open={modalAberto}
        onClose={() => setModalAberto(false)}
        onRegistrado={aoRegistrar}
        residenteFixo={residenteSelecionado}
        residentes={residentes}
        onPermissaoNegada={() => setSemPermissaoCriar(true)}
      />
    </div>
  )
}
