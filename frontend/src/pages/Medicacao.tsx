import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { Pill } from 'lucide-react'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { formatDate, formatDateTime, mensagemDeErro } from '../services/api'
import { getResidentesResumo, type ResidenteResumo } from '../services/plantao'
import { useAlergiasResidente } from '../hooks/useAlergias'
import { resumoAlergias } from '../services/alergias'
import {
  LIMITE_CONFERENCIA,
  SITUACOES,
  alertasPendentes,
  ativarPrescricao,
  criarMedicamento,
  criarPrescricao,
  encerrarPrescricao,
  fusoLocal,
  getMedicamentos,
  getPrescricoes,
  horariosDoIntervalo,
  INTERVALOS_HORAS,
  lerHorarios,
  ROTULO_TIPO_POSOLOGIA,
  rotuloMinutos,
  rotuloPosologia,
  substituirPrescricao,
  suspenderPrescricao,
  type AlertaPrescricao,
  type Medicamento,
  type Ativacao,
  type Prescricao,
  type PrescricaoNova,
  type TipoPosologia,
} from '../services/medicacao'
import { Button } from '../components/ui/button'
import { Input, Label } from '../components/ui/input'
import { Alert } from '../components/ui/feedback'
import { AcessoNegado, EmptyState, LoadingState } from '../components/ui/states'
import { hojeLocal } from '../lib/tempo'
import { AvisoHorariosPassados } from '../components/plantao/AvisoHorariosPassados'
import { DosesDoDia } from '../components/medicacao/DosesDoDia'
import { cn } from '../lib/utils'

/**
 * M9: prescrições do residente por situação, rascunho (prescritor = quem prescreve, E2.1),
 * ativação por tipo de posologia (#436: horários fixos, "a cada X horas" com prévia dos
 * horários, ou "se necessário" sem horários), suspender/encerrar/substituir com motivo e a
 * doses do dia (pós-QA E5.8: registrar e corrigir no mesmo cartão do Meu Plantão).
 * Ações só aparecem com a permissão correspondente; o backend é a autoridade.
 *
 * #345: ativar/substituir confere alergia e duplicidade no backend. Havendo
 * alerta, a tela mostra os avisos e pede justificativa; só quem tem
 * `prescricoes:confirmar_alerta` confirma. O sistema avisa; a pessoa decide.
 */

type Acao = 'ativar' | 'suspender' | 'encerrar' | 'substituir'

const ROTULO_ACAO: Record<Acao, string> = {
  ativar: 'Ativar',
  suspender: 'Suspender',
  encerrar: 'Encerrar',
  substituir: 'Substituir',
}

const ACOES_POR_SITUACAO: Record<string, Acao[]> = {
  rascunho: ['ativar', 'encerrar'],
  ativa: ['suspender', 'substituir', 'encerrar'],
  suspensa: ['substituir', 'encerrar'],
}

// Campos do formulário em texto; `paraPrescricao` converte e manda só os do tipo escolhido.
const VAZIA = {
  medicamento_id: '',
  dose: '',
  unidade: '',
  via: 'oral',
  frequencia: '',
  orientacoes: '',
  tipo_posologia: 'horarios_fixos' as TipoPosologia,
  intervalo_horas: '',
  sos_indicacao: '',
  sos_intervalo_horas: '',
  sos_max_doses_24h: '',
}
type FormNova = typeof VAZIA & { inicio: string }

const TIPOS: TipoPosologia[] = ['horarios_fixos', 'intervalo', 'se_necessario']

function paraPrescricao(f: FormNova, residenteId: string): PrescricaoNova {
  const base = {
    residente_id: residenteId, medicamento_id: f.medicamento_id, dose: f.dose, unidade: f.unidade, via: f.via,
    inicio: f.inicio, orientacoes: f.orientacoes, tipo_posologia: f.tipo_posologia,
  }
  if (f.tipo_posologia === 'intervalo') return limpar({ ...base, intervalo_horas: Number(f.intervalo_horas) })
  if (f.tipo_posologia === 'se_necessario') {
    return limpar({
      ...base, sos_indicacao: f.sos_indicacao.trim(),
      sos_intervalo_minimo_min: Math.round(Number(f.sos_intervalo_horas.replace(',', '.')) * 60),
      sos_max_doses_24h: Number(f.sos_max_doses_24h),
    })
  }
  return limpar({ ...base, frequencia: f.frequencia })
}

/** Posologia copiada na substituição: a nova versão mantém o tipo; frequência só em horário fixo. */
function posologiaDe(p: Prescricao): Partial<PrescricaoNova> {
  const tipo = (p.tipo_posologia ?? 'horarios_fixos') as TipoPosologia
  if (tipo === 'intervalo') return { tipo_posologia: tipo, intervalo_horas: p.intervalo_horas }
  if (tipo === 'se_necessario') {
    return { tipo_posologia: tipo, sos_indicacao: p.sos_indicacao, sos_intervalo_minimo_min: p.sos_intervalo_minimo_min,
             sos_max_doses_24h: p.sos_max_doses_24h }
  }
  return { tipo_posologia: tipo, frequencia: p.frequencia ?? '' }
}

// E1.1 (#371): "hoje" é o dia local da ILPI, não o do navegador.
const hoje = () => hojeLocal()

// Campos opcionais vazios não vão ao backend (o schema recusa string vazia).
function limpar(p: PrescricaoNova): PrescricaoNova {
  return Object.fromEntries(Object.entries(p).filter(([, v]) => v !== '' && v !== undefined && v !== null)) as unknown as PrescricaoNova
}

function nomeDoMedicamento(p: Prescricao, medicamentos: Medicamento[]): string {
  return p.medicamento_snapshot?.nome || medicamentos.find(m => m.id === p.medicamento_id)?.nome || 'Medicamento'
}

export function Medicacao() {
  const { id: residenteDaRota } = useParams()
  const { pode, status } = usePermissoesOuPadrao()
  // Espera as permissões: recarregar depois desmontaria um formulário já aberto.
  const permissoesProntas = status !== 'carregando'
  const [residentes, setResidentes] = useState<ResidenteResumo[]>([])
  const [residenteId, setResidenteId] = useState(residenteDaRota ?? '')
  const [medicamentos, setMedicamentos] = useState<Medicamento[]>([])
  const [prescricoes, setPrescricoes] = useState<Prescricao[]>([])
  // E3.2/E3.3: estado da lista. Vazio só depois de carregar com sucesso; 403 é negativa, sem lista por baixo.
  const [estadoLista, setEstadoLista] = useState<'carregando' | 'ok' | 'erro' | 'negado'>('carregando')
  const [erro, setErro] = useState('')
  const [sucesso, setSucesso] = useState('')
  // A cada recarga das prescrições (ativar, suspender...), as doses do dia também.
  const [versaoDoses, setVersaoDoses] = useState(0)

  const podeCriar = pode('prescricoes:criar')
  const podeAtualizar = pode('prescricoes:atualizar')
  const podeCadastrarMedicamento = pode('medicamentos:criar')
  const podeVerDoses = pode('doses_previstas:ler')
  const podeConfirmarAlerta = pode('prescricoes:confirmar_alerta')
  const alergias = useAlergiasResidente(residenteId || undefined)
  // #349: o aviso fica preso ao rascunho criado e some quando ele deixa de ser rascunho.
  const [avisosRascunho, setAvisosRascunho] = useState<{ id: string; alertas: AlertaPrescricao[] } | null>(null)

  useEffect(() => { if (residenteDaRota) setResidenteId(residenteDaRota) }, [residenteDaRota])

  useEffect(() => {
    if (!permissoesProntas) return
    getResidentesResumo().then(setResidentes).catch(() => setResidentes([]))
    if (pode('medicamentos:ler')) getMedicamentos().then(setMedicamentos).catch(() => setMedicamentos([]))
  }, [pode, permissoesProntas])

  const carregar = useCallback(async () => {
    if (!residenteId || !permissoesProntas) return
    try {
      setPrescricoes(await getPrescricoes(residenteId))
      setErro('')
      setEstadoLista('ok')
      setVersaoDoses(v => v + 1)
    } catch (e) {
      setPrescricoes([])
      const negado = (e as { response?: { status?: number } })?.response?.status === 403
      setEstadoLista(negado ? 'negado' : 'erro')
      if (negado) return
      setErro(mensagemDeErro(e, 'Não foi possível carregar as prescrições.'))
      return
    }
  }, [residenteId, permissoesProntas])

  // Outro residente: carregando, sem a lista do anterior.
  useEffect(() => { setEstadoLista('carregando'); setPrescricoes([]); carregar() }, [carregar])

  const residenteAtual = residentes.find(r => r.id === residenteId)
  const nomeResidente = residenteAtual?.nome
  const anotacaoAlergia = residenteAtual?.alergias?.trim() || ''
  const porPrescricao = useMemo(() => Object.fromEntries(prescricoes.map(p => [p.id, p])), [prescricoes])

  // `tratar` devolve true quando o próprio chamador cuidou do erro (ex.: alerta pendente, #345).
  // E3.1 (D62): `aoSucesso` (fechar o formulário) roda assim que a ação dá certo,
  // antes da nova consulta: com rede lenta o formulário não fica aberto após o sucesso.
  async function executar(promessa: Promise<unknown>, mensagem: string, tratar?: (e: unknown) => boolean,
                          aoSucesso?: () => void) {
    try {
      await promessa
      setSucesso(mensagem)
      setErro('')
      aoSucesso?.()
      await carregar()
      return true
    } catch (e) {
      setSucesso('')
      setErro(tratar?.(e) ? '' : mensagemDeErro(e, 'Não foi possível concluir a ação.'))
      return false
    }
  }

  async function salvarRascunho(p: PrescricaoNova) {
    let criada: Awaited<ReturnType<typeof criarPrescricao>> | undefined
    const ok = await executar(criarPrescricao(p).then(r => { criada = r }), 'Rascunho de prescrição criado.')
    setAvisosRascunho(ok && criada?.alertas?.length ? { id: criada.id, alertas: criada.alertas } : null)
    return ok
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-titulo-tela text-brand-ink">Medicação</h1>
        <p className="text-textMuted text-sm">
          {nomeResidente ? `Prescrições de ${nomeResidente}` : 'Prescrições e doses do dia por residente'}
        </p>
      </div>

      {!residenteDaRota && (
        <div className="max-w-md space-y-1">
          <Label htmlFor="med-residente">Residente</Label>
          <select id="med-residente" className="input w-full" value={residenteId}
                  onChange={e => { setResidenteId(e.target.value); setSucesso(''); setErro('') }}>
            <option value="">Selecione o residente</option>
            {residentes.map(r => <option key={r.id} value={r.id}>{r.nome}</option>)}
          </select>
        </div>
      )}
      {residenteDaRota && (
        <Link to={`/residentes/${residenteDaRota}`} className="text-sm font-medium text-primary hover:underline">
          Voltar ao prontuário
        </Link>
      )}

      {sucesso && <Alert variant="success">{sucesso}</Alert>}
      {erro && <Alert variant="error">{erro}</Alert>}
      {avisosRascunho && porPrescricao[avisosRascunho.id]?.situacao === 'rascunho' && (
        <Alert variant="warning">
          <p className="font-semibold">Atenção antes de ativar:</p>
          <ul className="list-disc pl-5">{avisosRascunho.alertas.map(a => <li key={a.chave}>{a.texto}</li>)}</ul>
        </Alert>
      )}

      {!residenteId ? (
        <EmptyState icon={Pill} title="Escolha um residente" description="Selecione o residente para ver as prescrições." />
      ) : estadoLista === 'negado' ? (
        <AcessoNegado oque="a Medicação" />
      ) : estadoLista === 'carregando' ? (
        <LoadingState label="Carregando prescrições…" />
      ) : estadoLista === 'erro' ? null : (
        <>
          {alergias.podeLer && (
            <section aria-label="Alergias do residente" className="space-y-1 text-sm">
              <p>
                <span className="font-semibold">Alergias: </span>
                {alergias.erro ? 'não foi possível carregar.'
                  : alergias.carregando ? 'carregando…'
                  : alergias.ativas?.length ? resumoAlergias(alergias.ativas)
                  : anotacaoAlergia ? `sem registro estruturado. Anotação anterior, não estruturada: "${anotacaoAlergia}"`
                  : 'não informadas.'}
              </p>
              <p className="text-textMuted">{LIMITE_CONFERENCIA}</p>
            </section>
          )}
          {podeCriar && (
            <NovaPrescricao residenteId={residenteId} medicamentos={medicamentos}
                            podeCadastrarMedicamento={podeCadastrarMedicamento}
                            aoCadastrarMedicamento={m => setMedicamentos(l => [...l, m])}
                            aoSalvar={salvarRascunho} aoCancelar={() => setErro('')} />
          )}

          {SITUACOES.map(({ value, label }) => {
            const lista = prescricoes.filter(p => p.situacao === value)
            if (!lista.length) return null
            return (
              <section key={value} aria-label={label} className="space-y-3">
                <h2 className="font-display text-titulo-secao text-brand-ink">{label} ({lista.length})</h2>
                {lista.map(p => (
                  <PrescricaoCartao key={p.id} prescricao={p} nome={nomeDoMedicamento(p, medicamentos)}
                                    podeAtualizar={podeAtualizar} podeConfirmarAlerta={podeConfirmarAlerta}
                                    executar={executar} aoCancelar={() => setErro('')} />
                ))}
              </section>
            )
          })}
          {!prescricoes.length && (
            <EmptyState icon={Pill} title="Nenhuma prescrição" description="Este residente ainda não tem prescrições registradas." />
          )}

          {podeVerDoses && (
            <section aria-label="Doses de hoje" className="space-y-2">
              <h2 className="font-display text-titulo-secao text-brand-ink">Doses de hoje</h2>
              <DosesDoDia residenteId={residenteId} nomeResidente={nomeResidente} prescricoes={porPrescricao}
                nomeDoMedicamento={p => nomeDoMedicamento(p, medicamentos)} pode={pode} versao={versaoDoses} />
            </section>
          )}
        </>
      )}
    </div>
  )
}

function Campo({ id, label, ...props }: { id: string; label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div className="space-y-1">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} {...props} />
    </div>
  )
}

function NovaPrescricao({ residenteId, medicamentos, podeCadastrarMedicamento, aoCadastrarMedicamento, aoSalvar, aoCancelar }: {
  residenteId: string
  medicamentos: Medicamento[]
  podeCadastrarMedicamento: boolean
  aoCadastrarMedicamento: (m: Medicamento) => void
  aoSalvar: (p: PrescricaoNova) => Promise<boolean>
  aoCancelar?: () => void
}) {
  const [aberto, setAberto] = useState(false)
  const [form, setForm] = useState<FormNova>({ ...VAZIA, inicio: hoje() })
  const [novoMedicamento, setNovoMedicamento] = useState('')
  const [novoPrincipio, setNovoPrincipio] = useState('')
  const [erroMedicamento, setErroMedicamento] = useState('')
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm(f => ({ ...f, [k]: e.target.value }))

  async function cadastrar() {
    try {
      const m = await criarMedicamento(novoMedicamento.trim(), novoPrincipio)
      aoCadastrarMedicamento(m)
      setForm(f => ({ ...f, medicamento_id: m.id }))
      setNovoMedicamento('')
      setNovoPrincipio('')
      setErroMedicamento('')
    } catch (e) {
      setErroMedicamento(mensagemDeErro(e, 'Não foi possível cadastrar o medicamento.'))
    }
  }

  async function enviar(e: FormEvent) {
    e.preventDefault()
    if (await aoSalvar(paraPrescricao(form, residenteId))) {
      setForm({ ...VAZIA, inicio: hoje() })
      setAberto(false)
    }
  }

  if (!aberto) return <Button onClick={() => setAberto(true)}>Nova prescrição</Button>

  return (
    <form onSubmit={enviar} aria-label="Nova prescrição" className="glass-strong space-y-4 rounded-card p-4">
      <h2 className="font-display text-titulo-secao text-brand-ink">Nova prescrição (rascunho)</h2>
      <p className="text-sm text-textMuted">
        O prescritor é você: nome e conselho vêm do seu cadastro. A prescrição só gera doses depois de ativada.
      </p>
      <div className="space-y-1">
        <Label htmlFor="np-medicamento">Medicamento</Label>
        <select id="np-medicamento" className="input w-full" required value={form.medicamento_id} onChange={set('medicamento_id')}>
          <option value="">Selecione</option>
          {medicamentos.filter(m => m.situacao !== 'inativo').map(m => (
            <option key={m.id} value={m.id}>{[m.nome, m.concentracao].filter(Boolean).join(' ')}</option>
          ))}
        </select>
      </div>
      {podeCadastrarMedicamento && (
        <div className="flex flex-wrap items-end gap-2">
          <Campo id="np-novo-med" label="Cadastrar medicamento" value={novoMedicamento}
                 onChange={e => setNovoMedicamento(e.target.value)} />
          <Campo id="np-novo-principio" label="Princípio ativo" placeholder="ex.: dipirona" value={novoPrincipio}
                 onChange={e => setNovoPrincipio(e.target.value)} />
          <Button type="button" variant="outline" disabled={!novoMedicamento.trim()} onClick={cadastrar}>Cadastrar</Button>
          {novoMedicamento.trim() && !novoPrincipio.trim() && (
            <p className="w-full text-sm text-alerta">
              Sem princípio ativo, a conferência de alergia e duplicidade usa só o nome do medicamento.
            </p>
          )}
          {erroMedicamento && <Alert variant="error">{erroMedicamento}</Alert>}
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Campo id="np-dose" label="Dose" required inputMode="decimal" value={form.dose} onChange={set('dose')} />
        <Campo id="np-unidade" label="Unidade" required placeholder="cp, mL, gotas" value={form.unidade} onChange={set('unidade')} />
        <Campo id="np-via" label="Via" required value={form.via} onChange={set('via')} />
        <Campo id="np-inicio" label="Início" type="date" required value={form.inicio} onChange={set('inicio')} />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Como é dado</legend>
        <div role="radiogroup" aria-label="Tipo de posologia" className="grid gap-2 sm:grid-cols-3">
          {TIPOS.map(tipo => (
            <label key={tipo} className={cn(
              'flex min-h-12 cursor-pointer items-center gap-2 rounded-card border p-3 text-sm font-medium',
              form.tipo_posologia === tipo ? 'border-primary bg-primary/10 text-primary' : 'border-border')}>
              <input type="radio" name="np-tipo" value={tipo} className="size-4 accent-primary"
                     checked={form.tipo_posologia === tipo} onChange={() => setForm(f => ({ ...f, tipo_posologia: tipo }))} />
              {ROTULO_TIPO_POSOLOGIA[tipo]}
            </label>
          ))}
        </div>
      </fieldset>
      {form.tipo_posologia === 'horarios_fixos' && (
        <Campo id="np-frequencia" label="Frequência" placeholder="ex.: 2 vezes ao dia (os horários vêm na ativação)" value={form.frequencia} onChange={set('frequencia')} />
      )}
      {form.tipo_posologia === 'intervalo' && (
        <div className="space-y-1">
          <Label htmlFor="np-intervalo">A cada</Label>
          <select id="np-intervalo" className="input w-full sm:w-60" required value={form.intervalo_horas} onChange={set('intervalo_horas')}>
            <option value="">Selecione</option>
            {INTERVALOS_HORAS.map(x => <option key={x} value={x}>{x === 1 ? '1 hora' : `${x} horas`}</option>)}
          </select>
          <p className="text-sm text-textMuted">O primeiro horário é informado na ativação; os demais saem dele.</p>
        </div>
      )}
      {form.tipo_posologia === 'se_necessario' && (
        <div className="space-y-3">
          <Campo id="np-sos-indicacao" label="Indicação (quando dar, como o prescritor orientou)" required maxLength={500}
                 value={form.sos_indicacao} onChange={set('sos_indicacao')} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo id="np-sos-intervalo" label="Intervalo mínimo entre doses (horas)" required type="number" inputMode="decimal"
                   min="0.5" max="24" step="0.5" value={form.sos_intervalo_horas} onChange={set('sos_intervalo_horas')} />
            <Campo id="np-sos-maximo" label="Máximo de doses em 24 horas" required type="number" inputMode="numeric"
                   min="1" max="48" step="1" value={form.sos_max_doses_24h} onChange={set('sos_max_doses_24h')} />
          </div>
          <p className="text-sm text-textMuted">
            Dar antes do intervalo mínimo ou acima do máximo não é bloqueado: o registro pede justificativa.
          </p>
        </div>
      )}
      {form.inicio && form.inicio < hoje() && (
        <p role="status" className="rounded-card border border-alerta bg-alerta-soft p-2 text-sm text-alerta-forte">
          O início ({formatDate(form.inicio)}) está no passado. Confira a data antes de salvar.
        </p>
      )}
      <Campo id="np-orientacoes" label="Orientações" value={form.orientacoes} onChange={set('orientacoes')} />
      <div className="flex gap-2">
        <Button type="submit">Salvar rascunho</Button>
        {/* E3.4/E3.5: Cancelar limpa o formulário e o erro da tentativa anterior. */}
        <Button type="button" variant="outline" onClick={() => {
          setForm({ ...VAZIA, inicio: hoje() }); setNovoMedicamento(''); setNovoPrincipio(''); setErroMedicamento('')
          setAberto(false); aoCancelar?.()
        }}>Cancelar</Button>
      </div>
    </form>
  )
}

function PrescricaoCartao({ prescricao: p, nome, podeAtualizar, podeConfirmarAlerta, executar, aoCancelar }: {
  prescricao: Prescricao
  nome: string
  podeAtualizar: boolean
  podeConfirmarAlerta: boolean
  executar: (promessa: Promise<unknown>, mensagem: string, tratar?: (e: unknown) => boolean, aoSucesso?: () => void) => Promise<boolean>
  /** E3.4 (D62): Cancelar tira da tela o erro da tentativa anterior. */
  aoCancelar?: () => void
}) {
  const [acao, setAcao] = useState<Acao | null>(null)
  const [motivo, setMotivo] = useState('')
  const [horarios, setHorarios] = useState(p.programacao?.horarios.join(', ') ?? '')
  const tipo = (p.tipo_posologia ?? 'horarios_fixos') as TipoPosologia
  // "A cada X horas": o primeiro horário gera os demais; a prévia usa a mesma conta do servidor.
  const [primeiro, setPrimeiro] = useState(p.programacao?.horarios?.[0] ?? '')
  const horariosDaAtivacao = tipo === 'intervalo' ? horariosDoIntervalo(primeiro, p.intervalo_horas ?? 0)
    : tipo === 'se_necessario' ? [] : lerHorarios(horarios)
  const [dose, setDose] = useState(p.dose)
  // #345: avisos devolvidos pelo backend (409) e a justificativa de quem confirma.
  const [alertas, setAlertas] = useState<AlertaPrescricao[] | null>(null)
  const [justificativa, setJustificativa] = useState('')
  const exigem = alertas?.filter(a => a.requer_confirmacao) ?? []
  const acoes = podeAtualizar ? (ACOES_POR_SITUACAO[p.situacao] ?? []) : []
  // #387 (E2.7, D31): o motivo é o da situação atual (o card encerrado mostrava o da suspensão).
  const motivoDaSituacao = p.situacao === 'encerrada' ? p.motivo_encerramento
    : p.situacao === 'suspensa' ? p.motivo_suspensao
    : p.situacao === 'substituida' ? p.motivo_substituicao : null
  const rotuloMotivo = p.situacao === 'encerrada' ? 'Motivo do encerramento'
    : p.situacao === 'suspensa' ? 'Motivo da suspensão' : 'Motivo da substituição'

  async function confirmar(e: FormEvent) {
    e.preventDefault()
    if (!acao) return
    const confirmacao = exigem.length
      ? { confirmacoes: exigem.map(a => a.chave), justificativa_alerta: justificativa.trim() }
      : {}
    const programacao: Ativacao = {
      timezone: fusoLocal(), vigencia_inicio: new Date().toISOString(), ...confirmacao,
      ...(tipo === 'intervalo' ? { primeiro_horario: primeiro } : tipo === 'se_necessario' ? {} : { horarios: lerHorarios(horarios) }),
    }
    let promessa: Promise<unknown>
    if (acao === 'ativar') promessa = ativarPrescricao(p.id, programacao)
    else if (acao === 'suspender') promessa = suspenderPrescricao(p.id, motivo.trim())
    else if (acao === 'encerrar') promessa = encerrarPrescricao(p.id, motivo.trim())
    else promessa = substituirPrescricao(p.id, {
      motivo: motivo.trim(),
      programacao,
      prescricao: limpar({
        residente_id: p.residente_id, medicamento_id: p.medicamento_id, dose: dose.trim(), unidade: p.unidade ?? '', via: p.via ?? '',
        inicio: hoje(), orientacoes: p.orientacoes ?? '', ...posologiaDe(p),
      }),
    })
    const mensagens: Record<Acao, string> = {
      ativar: 'Prescrição ativada.', suspender: 'Prescrição suspensa.',
      encerrar: 'Prescrição encerrada.', substituir: 'Prescrição substituída por nova versão.',
    }
    const tratar = (e: unknown) => {
      const pendentes = alertasPendentes(e)
      if (!pendentes) return false
      // Alerta novo entre a tela e o envio: a lista muda e a confirmação recomeça.
      setAlertas(pendentes)
      return true
    }
    await executar(promessa, mensagens[acao], tratar, fechar)
  }

  function fechar() {
    setAcao(null)
    setAlertas(null)
    setJustificativa('')
  }

  const precisaMotivo = acao !== null && acao !== 'ativar'
  const precisaHorarios = acao === 'ativar' || acao === 'substituir'

  return (
    <article aria-label={nome} className="glass space-y-2 rounded-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-semibold">{nome} — {p.dose} {p.unidade} · {p.via}</p>
          <p className="text-sm text-textMuted">
            {/* E3.4 (D62): com horários, o resumo sai deles (o texto livre antigo podia citar outra quantidade).
                #436: "Se necessário · indicação" e "a cada X h" vêm do tipo de posologia. */}
            {(() => { const r = rotuloPosologia(p, { comHorarios: false }); return r ? `${r} · ` : '' })()}Prescritor: {p.prescritor_nome ?? p.prescritor}
            {p.prescritor_conselho && p.prescritor_numero ? ` (${p.prescritor_conselho} ${p.prescritor_numero}${p.prescritor_uf ? `/${p.prescritor_uf}` : ''})` : ''}
          </p>
          {p.inicio ? <p className="text-sm">Início: {formatDate(p.inicio)}</p> : null}
          {p.programacao?.horarios?.length ? <p className="text-sm">Horários: {p.programacao.horarios.join(', ')}</p> : null}
          {tipo === 'se_necessario' && p.sos_intervalo_minimo_min && p.sos_max_doses_24h ? (
            <p className="text-sm">
              Intervalo mínimo: {rotuloMinutos(p.sos_intervalo_minimo_min)} · Máximo: {p.sos_max_doses_24h} {p.sos_max_doses_24h === 1 ? 'dose' : 'doses'} em 24 horas
            </p>
          ) : null}
          {motivoDaSituacao && <p className="text-sm">{rotuloMotivo}: {motivoDaSituacao}</p>}
          {p.motivo_versao && <p className="text-sm">Substitui a versão anterior. Motivo: {p.motivo_versao}</p>}
          {p.situacao === 'encerrada' && p.motivo_suspensao && <p className="text-sm text-textMuted">Antes, suspensa: {p.motivo_suspensao}</p>}
          {(p.alertas_confirmados ?? []).map((a, i) => (
            <p key={i} className="text-sm">
              Alerta confirmado: {a.texto}{a.justificativa ? ` Justificativa: ${a.justificativa}` : ''}
              {a.confirmado_por_nome ? ` (${a.confirmado_por_nome}${a.confirmado_em ? `, ${formatDateTime(a.confirmado_em)}` : ''})` : ''}
            </p>
          ))}
          {p.orientacoes && <p className="text-sm">Orientações: {p.orientacoes}</p>}
        </div>
      </div>
      {acoes.length > 0 && !acao && (
        <div className="flex flex-wrap gap-2">
          {acoes.map(a => (
            <Button key={a} variant={a === 'ativar' ? 'default' : 'outline'}
                    onClick={() => { setAcao(a); setMotivo(''); setAlertas(null); setJustificativa('') }}>{ROTULO_ACAO[a]}</Button>
          ))}
        </div>
      )}
      {acao && (
        <form onSubmit={confirmar} aria-label={`${ROTULO_ACAO[acao]} prescrição`} className="space-y-3 border-t pt-3">
          {acao === 'substituir' && (
            <Campo id={`dose-${p.id}`} label="Nova dose" required value={dose} onChange={e => setDose(e.target.value)} />
          )}
          {precisaHorarios && tipo === 'horarios_fixos' && (
            <Campo id={`horarios-${p.id}`} label="Horários fixos (ex.: 08:00, 20:00)" required value={horarios}
                   onChange={e => setHorarios(e.target.value)} />
          )}
          {precisaHorarios && tipo === 'intervalo' && (
            <div className="space-y-1">
              <Campo id={`primeiro-${p.id}`} label={`Primeiro horário (a cada ${p.intervalo_horas} h)`} type="time" required
                     value={primeiro} onChange={e => setPrimeiro(e.target.value)} />
              <p role="status" className="text-sm">
                {horariosDaAtivacao.length ? `Horários do dia: ${horariosDaAtivacao.join(', ')}` : 'Informe o primeiro horário para ver os horários do dia.'}
              </p>
            </div>
          )}
          {precisaHorarios && tipo === 'se_necessario' && (
            <p className="text-sm">Sem horários: a dose é registrada quando for necessária ({p.sos_indicacao}).</p>
          )}
          {precisaHorarios && tipo !== 'se_necessario' && <AvisoHorariosPassados horarios={horariosDaAtivacao} oQue="A dose" />}
          {precisaMotivo && (
            <Campo id={`motivo-${p.id}`} label="Motivo" required value={motivo} onChange={e => setMotivo(e.target.value)} />
          )}
          {alertas && (
            <div role="alert" aria-label="Alertas da prescrição" className="space-y-2 rounded-card border border-alerta p-3">
              <p className="font-semibold">Confira antes de continuar:</p>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {alertas.map(a => (
                  <li key={a.chave}>{a.texto}{a.requer_confirmacao ? '' : ' (só informativo)'}</li>
                ))}
              </ul>
              <p className="text-xs text-textMuted">{LIMITE_CONFERENCIA}</p>
              {exigem.length > 0 && (podeConfirmarAlerta ? (
                <div className="space-y-1">
                  <Label htmlFor={`justificativa-${p.id}`}>Justificativa para seguir mesmo assim</Label>
                  <textarea id={`justificativa-${p.id}`} className="input min-h-20 w-full" required value={justificativa}
                            onChange={e => setJustificativa(e.target.value)} />
                </div>
              ) : (
                <p className="text-sm">
                  Você não pode confirmar este alerta. Peça a quem tem essa permissão (enfermagem, médico ou RT).
                </p>
              ))}
            </div>
          )}
          <div className="flex gap-2">
            {exigem.length > 0 ? (
              podeConfirmarAlerta && (
                <Button type="submit" disabled={!justificativa.trim()}>Confirmar mesmo assim</Button>
              )
            ) : (
              <Button type="submit">Confirmar</Button>
            )}
            <Button type="button" variant="outline" onClick={() => { fechar(); aoCancelar?.() }}>Cancelar</Button>
          </div>
        </form>
      )}
    </article>
  )
}
