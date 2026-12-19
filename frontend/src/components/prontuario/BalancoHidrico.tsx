import { useCallback, useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, Droplets, History, Lock, LockOpen, Plus } from 'lucide-react'
import { mensagemDeErro } from '../../services/api'
import {
  corrigirLiquido, deslocarDia, fecharBalanco, formatarMl, formatarSaldo, getBalanco, listarFechamentos, reabrirBalanco,
  registrarLiquido, rotuloVia, ROTULO_TURNO, VIAS, VOLUME_CONFIRMAR_ML, VOLUME_MAXIMO_ML,
  type Consolidado, type Fechamento, type MedidaRapida, type RegistroLiquido, type TipoLiquido,
} from '../../services/balancoHidrico'
import { formatarHoraDoItem } from '../../lib/tempo'
import { cn } from '../../lib/utils'
import { Button } from '../ui/button'
import { Dialog, DialogContent } from '../ui/dialog'
import { Input, Label } from '../ui/input'
import { ErrorState, LoadingState } from '../ui/states'

/**
 * S6.4 (#467): cartão "Balanço hídrico" da aba Hoje. Período de 24 h a partir da hora
 * da ILPI; entradas, saídas, saldo e subtotais por turno, só informativos (D12: sem
 * faixa, cor de "anormal" ou alerta). Saída sem medida não vira mL: o saldo é parcial (D9).
 * Registrar, corrigir e fechar seguem as chaves da sessão; o backend decide (RBAC).
 */
const FALHA = 'Não foi possível salvar. Tente de novo.'
const CHIPS_ML = [50, 100, 150, 200, 250]
const SHEET = 'max-sm:bottom-0 max-sm:left-0 max-sm:top-auto max-sm:max-h-[92vh] max-sm:w-full max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:rounded-b-none max-sm:pb-[max(1.5rem,env(safe-area-inset-bottom))]'
const AREA = 'w-full rounded-lg border border-input bg-card px-3 py-2 text-sm'
const chip = (marcado: boolean) => cn('min-h-[48px] rounded-xl border-2 px-4 text-sm font-semibold transition-colors',
  marcado ? 'border-primary bg-brand-soft text-primary' : 'border-border text-foreground hover:bg-muted')

type Carga = { status: 'carregando' } | { status: 'ok'; dados: Consolidado } | { status: 'erro' }

/** Início e fim sempre com o dia ("18/12 07:00 a 19/12 07:00"). */
function periodoTexto(c: Pick<Consolidado, 'periodo_inicio' | 'periodo_fim'>) {
  return `${formatarHoraDoItem(c.periodo_inicio, new Date(0))} a ${formatarHoraDoItem(c.periodo_fim, new Date(0))}`
}

function quantidade(r: RegistroLiquido) {
  if (r.sem_medida) return 'sem medida'
  return `${formatarMl(r.volume_ml ?? 0)}${r.medida ? ` (${r.medida})` : ''}`
}

const rotuloTipo = (tipo: string) => (tipo === 'entrada' ? 'Entrada' : 'Saída')

export function BalancoHidrico({ residenteId, nomeResidente, pode, versao = 0 }: {
  residenteId: string
  nomeResidente?: string
  pode: (chave?: string) => boolean
  versao?: number
}) {
  const [dia, setDia] = useState<string | undefined>(undefined)
  const [carga, setCarga] = useState<Carga>({ status: 'carregando' })
  const [registrando, setRegistrando] = useState<TipoLiquido | null>(null)
  const [corrigindo, setCorrigindo] = useState<RegistroLiquido | null>(null)
  const [fechando, setFechando] = useState(false)
  const [reabrindo, setReabrindo] = useState<Fechamento | null>(null)
  const [historico, setHistorico] = useState<Fechamento[] | null>(null)
  const [sucesso, setSucesso] = useState('')

  const carregar = useCallback(() => {
    setCarga({ status: 'carregando' })
    // Resposta fora do contrato vira o estado de erro do cartão, sem derrubar a aba inteira.
    getBalanco(residenteId, dia)
      .then(dados => setCarga(dados?.totais && Array.isArray(dados.registros) ? { status: 'ok', dados } : { status: 'erro' }))
      .catch(() => setCarga({ status: 'erro' }))
  }, [residenteId, dia])

  useEffect(() => { carregar() }, [carregar, versao])

  function concluido(texto: string) {
    setSucesso(texto)
    setHistorico(null)
    carregar()
  }

  const c = carga.status === 'ok' ? carga.dados : null
  const fechado = Boolean(c?.fechamento)
  // O registro é do instante atual: só no período em curso (o atraso de até 24 h fica para o Corrigir).
  const podeRegistrar = pode('balanco_hidrico:registrar') && !fechado && Boolean(c?.aberto)
  const podeCorrigir = pode('balanco_hidrico:corrigir') && !fechado
  const podeFechar = pode('balanco_hidrico:fechar')

  return (
    <section aria-labelledby="balanco-titulo" className="card space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="balanco-titulo" className="flex items-center gap-2 text-base font-semibold text-foreground">
          <Droplets className="size-5 text-primary" aria-hidden="true" /> Balanço hídrico
        </h2>
        {c && (
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon" aria-label="Período anterior" onClick={() => { setSucesso(''); setDia(deslocarDia(c.dia, -1)) }}>
              <ChevronLeft aria-hidden="true" />
            </Button>
            <Button variant="ghost" size="icon" aria-label="Próximo período" disabled={c.aberto}
              onClick={() => { setSucesso(''); setDia(deslocarDia(c.dia, 1)) }}>
              <ChevronRight aria-hidden="true" />
            </Button>
          </div>
        )}
      </div>
      {sucesso && <p role="status" className="text-sm font-medium text-brand">{sucesso}</p>}

      {carga.status === 'carregando' ? (
        <LoadingState label="Carregando o balanço…" />
      ) : !c ? (
        <ErrorState title="Não foi possível carregar o balanço" description="Tente de novo em instantes." onRetry={carregar} />
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            Período {periodoTexto(c)} · {c.fechamento
              ? `fechado por ${c.fechamento.fechado_por_nome || 'equipe'}`
              : c.aberto ? 'em andamento' : 'aguardando fechamento'}
          </p>
          <dl className="grid grid-cols-3 gap-2 text-center">
            {[['Entradas', formatarMl(c.totais.entrada_ml)], ['Saídas', formatarMl(c.totais.saida_ml)], ['Saldo', formatarSaldo(c.totais.saldo_ml)]].map(([rotulo, valor]) => (
              <div key={rotulo} className="rounded-lg bg-muted px-2 py-3">
                <dt className="text-xs text-muted-foreground">{rotulo}</dt>
                <dd className="text-base font-semibold text-foreground">{valor}</dd>
              </div>
            ))}
          </dl>
          {c.totais.saidas_sem_medida > 0 && (
            <p className="text-sm text-foreground">
              Saldo parcial: {c.totais.saidas_sem_medida} {c.totais.saidas_sem_medida === 1 ? 'saída sem medida' : 'saídas sem medida'}.
            </p>
          )}
          {c.por_turno.length > 0 && (
            <ul aria-label="Por turno" className="flex flex-wrap gap-2 text-xs text-muted-foreground">
              {c.por_turno.map(t => (
                <li key={t.chave} className="rounded-full bg-muted px-3 py-1">
                  {ROTULO_TURNO[t.chave] ?? t.chave}: entrada {formatarMl(t.entrada_ml)}, saída {formatarMl(t.saida_ml)}
                </li>
              ))}
            </ul>
          )}

          <div className="flex flex-wrap gap-2">
            {podeRegistrar && (
              <>
                <Button variant="outline" onClick={() => { setSucesso(''); setRegistrando('entrada') }}>
                  <Plus aria-hidden="true" /> Registrar entrada
                </Button>
                <Button variant="outline" onClick={() => { setSucesso(''); setRegistrando('saida') }}>
                  <Plus aria-hidden="true" /> Registrar saída
                </Button>
              </>
            )}
            {podeFechar && c.pode_fechar && (
              <Button onClick={() => { setSucesso(''); setFechando(true) }}><Lock aria-hidden="true" /> Fechar balanço</Button>
            )}
            {podeFechar && c.fechamento && (
              <Button variant="outline" onClick={() => { setSucesso(''); setReabrindo(c.fechamento!) }}>
                <LockOpen aria-hidden="true" /> Reabrir para corrigir
              </Button>
            )}
          </div>

          {c.registros.length === 0 ? (
            <p className="py-2 text-sm text-muted-foreground">Nenhum registro neste período.</p>
          ) : (
            <ul aria-label="Registros do período" className="space-y-2">
              {c.registros.map(r => (
                <li key={r.id} className={cn('flex min-h-[52px] flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-muted px-3 py-2 text-sm',
                  r.estornado_em && 'opacity-70')}>
                  <span className="shrink-0 font-semibold">{formatarHoraDoItem(r.ocorrido_em)}</span>
                  <span className="min-w-0 flex-1">
                    {rotuloTipo(r.tipo)} · {rotuloVia(r.tipo, r.via)} · {quantidade(r)}
                    {r.autor_nome && <span className="text-muted-foreground"> · {r.autor_nome}</span>}
                    {r.estornado_em && <span className="block text-xs text-muted-foreground">Corrigido: {r.motivo_estorno}</span>}
                  </span>
                  {podeCorrigir && !r.estornado_em && (
                    <Button variant="outline" size="sm" className="min-h-[44px]"
                      aria-label={`Corrigir ${rotuloTipo(r.tipo).toLowerCase()} das ${formatarHoraDoItem(r.ocorrido_em)}`}
                      onClick={() => { setSucesso(''); setCorrigindo(r) }}>
                      Corrigir
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}

          <div>
            {historico === null ? (
              <Button variant="link" className="px-0" onClick={() => listarFechamentos(residenteId).then(setHistorico).catch(() => setHistorico([]))}>
                <History aria-hidden="true" /> Ver fechamentos anteriores
              </Button>
            ) : historico.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nenhum fechamento registrado.</p>
            ) : (
              <ul aria-label="Fechamentos" className="space-y-1 text-sm">
                {historico.map(f => (
                  <li key={f.id} className={cn(f.estornado_em && 'text-muted-foreground')}>
                    {periodoTexto(f)}: entrada {formatarMl(f.total_entrada_ml)}, saída {formatarMl(f.total_saida_ml)}, saldo {formatarSaldo(f.saldo_ml)}
                    {f.saidas_sem_medida > 0 && ` (${f.saidas_sem_medida} sem medida)`} · {f.fechado_por_nome || 'equipe'}
                    {f.estornado_em && ` · reaberto: ${f.motivo_estorno}`}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}

      <RegistrarLiquido
        aberto={registrando}
        residenteId={residenteId}
        nomeResidente={nomeResidente}
        medidas={c?.medidas ?? []}
        onFechar={() => setRegistrando(null)}
        onSalvo={texto => { setRegistrando(null); concluido(texto) }}
      />
      <Dialog open={corrigindo !== null} onOpenChange={a => { if (!a) setCorrigindo(null) }}>
        {corrigindo && (
          <DialogContent title="Corrigir registro" description="O registro original fica, marcado como corrigido." className={SHEET}>
            <CorrigirForm registro={corrigindo} onSalvo={() => { setCorrigindo(null); concluido('Registro corrigido.') }} />
          </DialogContent>
        )}
      </Dialog>
      <Dialog open={fechando} onOpenChange={setFechando}>
        {fechando && c && (
          <DialogContent title="Fechar balanço" description={`Período ${periodoTexto(c)}`} className={SHEET}>
            <FecharForm consolidado={c} onSalvo={() => { setFechando(false); concluido('Balanço fechado.') }} />
          </DialogContent>
        )}
      </Dialog>
      <Dialog open={reabrindo !== null} onOpenChange={a => { if (!a) setReabrindo(null) }}>
        {reabrindo && (
          <DialogContent title="Reabrir balanço" description="O fechamento fica no histórico, marcado como reaberto." className={SHEET}>
            <MotivoForm id="bh-motivo-reabrir" rotulo="Motivo da reabertura" botao="Reabrir"
              enviar={motivo => reabrirBalanco(reabrindo.id, motivo)}
              onSalvo={() => { setReabrindo(null); concluido('Balanço reaberto. Corrija e feche de novo.') }} />
          </DialogContent>
        )}
      </Dialog>
    </section>
  )
}

/**
 * Diálogo de registro de líquidos (também usado pelo atalho do Registrar cuidado, S6.5).
 * Medida rápida da ILPI (o servidor põe o volume configurado) ou mL; saída pode ser "sem medida".
 * Registra no instante atual.
 */
export function RegistrarLiquido({ aberto, residenteId, nomeResidente, medidas, onFechar, onSalvo }: {
  aberto: TipoLiquido | null
  residenteId: string
  nomeResidente?: string
  medidas: MedidaRapida[]
  onFechar: () => void
  onSalvo: (mensagem: string) => void
}) {
  return (
    <Dialog open={aberto !== null} onOpenChange={a => { if (!a) onFechar() }}>
      {aberto && (
        <DialogContent title="Registrar líquidos" description={nomeResidente} focarConteudo className={SHEET}>
          <RegistrarForm key={aberto} tipoInicial={aberto} residenteId={residenteId} medidas={medidas} onSalvo={onSalvo} />
        </DialogContent>
      )}
    </Dialog>
  )
}

function RegistrarForm({ tipoInicial, residenteId, medidas, onSalvo }: {
  tipoInicial: TipoLiquido
  residenteId: string
  medidas: MedidaRapida[]
  onSalvo: (mensagem: string) => void
}) {
  const [tipo, setTipo] = useState<TipoLiquido>(tipoInicial)
  const [via, setVia] = useState(VIAS[tipoInicial][0].valor)
  const [medida, setMedida] = useState<string | null>(null)
  const [ml, setMl] = useState('')
  const [semMedida, setSemMedida] = useState(false)
  const [confirmado, setConfirmado] = useState(false)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')

  const volume = ml.trim() ? Number(ml) : null
  const volumeInvalido = volume !== null && (volume < 1 || volume > VOLUME_MAXIMO_ML)
  const pedeConfirmacao = volume !== null && !volumeInvalido && volume > VOLUME_CONFIRMAR_ML
  const temQuantidade = semMedida || medida !== null || (volume !== null && !volumeInvalido)
  const podeEnviar = temQuantidade && (!pedeConfirmacao || confirmado) && !enviando

  function limparQuantidade() {
    setMedida(null); setMl(''); setSemMedida(false); setConfirmado(false)
  }
  function trocarTipo(novo: TipoLiquido) {
    setTipo(novo); setVia(VIAS[novo][0].valor); limparQuantidade(); setErro('')
  }

  async function enviar() {
    setEnviando(true); setErro('')
    try {
      await registrarLiquido({
        residente_id: residenteId, tipo, via, ocorrido_em: new Date().toISOString(),
        ...(semMedida ? { sem_medida: true } : medida ? { medida } : { volume_ml: volume! }),
      })
      const quanto = semMedida ? 'sem medida' : medida ?? formatarMl(volume!)
      onSalvo(`${rotuloTipo(tipo)} registrada: ${quanto}.`)
    } catch (e) {
      setErro(mensagemDeErro(e, FALHA))
      setEnviando(false)
    }
  }

  return (
    <div className="space-y-4">
      <div role="group" aria-label="Entrada ou saída" className="grid grid-cols-2 gap-2">
        {(['entrada', 'saida'] as const).map(t => (
          <button key={t} type="button" aria-pressed={tipo === t} className={chip(tipo === t)} onClick={() => trocarTipo(t)}>
            {rotuloTipo(t)}
          </button>
        ))}
      </div>
      <div className="space-y-1">
        <div id="bh-via" className="text-sm font-medium">Via</div>
        <div role="group" aria-labelledby="bh-via" className="flex flex-wrap gap-2">
          {VIAS[tipo].map(v => (
            <button key={v.valor} type="button" aria-pressed={via === v.valor} className={chip(via === v.valor)} onClick={() => setVia(v.valor)}>
              {v.rotulo}
            </button>
          ))}
        </div>
      </div>
      {medidas.length > 0 && (
        <div className="space-y-1">
          <div id="bh-medidas" className="text-sm font-medium">Medidas da casa</div>
          <div role="group" aria-labelledby="bh-medidas" className="flex flex-wrap gap-2">
            {medidas.map(m => (
              <button key={m.nome} type="button" aria-pressed={medida === m.nome} className={chip(medida === m.nome)}
                onClick={() => { const nova = medida === m.nome ? null : m.nome; limparQuantidade(); setMedida(nova) }}>
                {m.nome} · {formatarMl(m.volume_ml)}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="space-y-1">
        <div id="bh-ml" className="text-sm font-medium">Quantidade em mL</div>
        <div role="group" aria-labelledby="bh-ml" className="flex flex-wrap gap-2">
          {CHIPS_ML.map(v => (
            <button key={v} type="button" aria-pressed={!medida && volume === v} className={chip(!medida && volume === v)}
              onClick={() => { limparQuantidade(); setMl(String(v)) }}>
              {v} mL
            </button>
          ))}
        </div>
        <Label htmlFor="bh-ml-campo" className="sr-only">Outro valor em mL</Label>
        <Input id="bh-ml-campo" inputMode="numeric" placeholder="Outro valor (mL)" value={ml}
          onChange={e => { const valor = e.target.value.replace(/\D/g, ''); limparQuantidade(); setMl(valor) }} />
        {volumeInvalido && <p role="alert" className="text-sm text-critico-texto">Informe de 1 a {VOLUME_MAXIMO_ML.toLocaleString('pt-BR')} mL.</p>}
      </div>
      {tipo === 'saida' && (
        <button type="button" aria-pressed={semMedida} className={chip(semMedida)}
          onClick={() => { const novo = !semMedida; limparQuantidade(); setSemMedida(novo) }}>
          Sem medida (ex.: fralda sem pesar)
        </button>
      )}
      {pedeConfirmacao && (
        <label className="flex min-h-[44px] items-center gap-2 text-sm">
          <input type="checkbox" className="size-5" checked={confirmado} onChange={e => setConfirmado(e.target.checked)} />
          Confirmo {formatarMl(volume!)} neste registro.
        </label>
      )}
      {erro && <p role="alert" className="text-sm text-critico-texto">{erro}</p>}
      <Button className="w-full" disabled={!podeEnviar} onClick={enviar}>{enviando ? 'Salvando…' : 'Registrar'}</Button>
    </div>
  )
}

function CorrigirForm({ registro, onSalvo }: { registro: RegistroLiquido; onSalvo: () => void }) {
  const [motivo, setMotivo] = useState('')
  const [ml, setMl] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')
  const volume = ml.trim() ? Number(ml) : null
  const invalido = volume !== null && (volume < 1 || volume > VOLUME_MAXIMO_ML)

  async function enviar() {
    setEnviando(true); setErro('')
    try {
      // O valor certo vai como substituto no mesmo horário, tipo e via; vazio só anula.
      await corrigirLiquido(registro.id, motivo, volume !== null ? {
        residente_id: registro.residente_id, tipo: registro.tipo, via: registro.via, volume_ml: volume, ocorrido_em: registro.ocorrido_em,
      } : undefined)
      onSalvo()
    } catch (e) {
      setErro(mensagemDeErro(e, FALHA))
      setEnviando(false)
    }
  }

  return (
    <div className="space-y-4">
      <p className="text-sm">
        {rotuloTipo(registro.tipo)} · {rotuloVia(registro.tipo, registro.via)} · {quantidade(registro)} · {formatarHoraDoItem(registro.ocorrido_em)}
      </p>
      <div className="space-y-1">
        <Label htmlFor="bh-motivo">Motivo da correção</Label>
        <textarea id="bh-motivo" rows={2} className={AREA} value={motivo} onChange={e => setMotivo(e.target.value)} />
      </div>
      <div className="space-y-1">
        <Label htmlFor="bh-correto">Valor certo em mL (vazio: só anula o registro)</Label>
        <Input id="bh-correto" inputMode="numeric" value={ml} onChange={e => setMl(e.target.value.replace(/\D/g, ''))} />
        {invalido && <p role="alert" className="text-sm text-critico-texto">Informe de 1 a {VOLUME_MAXIMO_ML.toLocaleString('pt-BR')} mL.</p>}
      </div>
      {erro && <p role="alert" className="text-sm text-critico-texto">{erro}</p>}
      <Button className="w-full" disabled={!motivo.trim() || invalido || enviando} onClick={enviar}>
        {enviando ? 'Salvando…' : 'Salvar correção'}
      </Button>
    </div>
  )
}

function FecharForm({ consolidado: c, onSalvo }: { consolidado: Consolidado; onSalvo: () => void }) {
  const [observacao, setObservacao] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')

  async function enviar() {
    setEnviando(true); setErro('')
    try {
      await fecharBalanco(c.residente_id, c.dia, observacao)
      onSalvo()
    } catch (e) {
      setErro(mensagemDeErro(e, FALHA))
      setEnviando(false)
    }
  }

  return (
    <div className="space-y-4">
      <p className="text-sm">
        Entradas {formatarMl(c.totais.entrada_ml)}, saídas {formatarMl(c.totais.saida_ml)}, saldo {formatarSaldo(c.totais.saldo_ml)}
        {c.totais.saidas_sem_medida > 0 && ` (parcial: ${c.totais.saidas_sem_medida} sem medida)`}.
        Depois de fechado, o período não recebe nem perde registros.
      </p>
      <div className="space-y-1">
        <Label htmlFor="bh-obs">Observação (opcional)</Label>
        <textarea id="bh-obs" rows={2} className={AREA} value={observacao} onChange={e => setObservacao(e.target.value)} />
      </div>
      {erro && <p role="alert" className="text-sm text-critico-texto">{erro}</p>}
      <Button className="w-full" disabled={enviando} onClick={enviar}>{enviando ? 'Salvando…' : 'Fechar balanço'}</Button>
    </div>
  )
}

function MotivoForm({ id, rotulo, botao, enviar, onSalvo }: {
  id: string
  rotulo: string
  botao: string
  enviar: (motivo: string) => Promise<unknown>
  onSalvo: () => void
}) {
  const [motivo, setMotivo] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState('')

  async function confirmar() {
    setEnviando(true); setErro('')
    try {
      await enviar(motivo)
      onSalvo()
    } catch (e) {
      setErro(mensagemDeErro(e, FALHA))
      setEnviando(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <Label htmlFor={id}>{rotulo}</Label>
        <textarea id={id} rows={2} className={AREA} value={motivo} onChange={e => setMotivo(e.target.value)} />
      </div>
      {erro && <p role="alert" className="text-sm text-critico-texto">{erro}</p>}
      <Button className="w-full" disabled={!motivo.trim() || enviando} onClick={confirmar}>{enviando ? 'Salvando…' : botao}</Button>
    </div>
  )
}
