import { deCampoDataHora, paraCampoDataHora } from '../../lib/tempo'
import { useState } from 'react'
import { Ban, CircleCheck, CircleX, Clock, Droplets, MessageSquarePlus } from 'lucide-react'
import { formatDateTime, mensagemDeErro } from '../../services/api'
import { Dialog, DialogContent } from '../ui/dialog'
import { cn } from '../../lib/utils'
import { BotaoDitar } from './Ditado'
import { CamposDetalhesCuidado } from './CamposDetalhesCuidado'
import { detalhesParaEnvio, type Detalhes } from '../../lib/cuidadoDetalhes'
import { RegistrarLiquido } from '../prontuario/BalancoHidrico'
import { getBalanco, type MedidaRapida } from '../../services/balancoHidrico'
import { usePermissoesOuPadrao } from '../../context/PermissoesContext'
import {
  divergenciasPendentes,
  type Divergencia,
  PERCENTUAIS_CONSUMO,
  ehRefeicao,
  ROTULO_RESULTADO_CUIDADO,
  registrarCuidado,
  type PercentualConsumido,
  rotuloDoItem,
  type PlantaoItem,
  type ResultadoCuidado,
} from '../../services/plantao'

const FALHA = 'Não foi possível salvar. Tentar novamente.'

// G7: até 24 h para trás; futuro nunca (o backend também recusa).
const JANELA_OUTRO_HORARIO_MS = 24 * 60 * 60 * 1000

// `datetime-local` sem segundos, na hora local da ILPI (E1.1), não do aparelho.
function paraCampoLocal(ms: number): string {
  return paraCampoDataHora(new Date(ms))
}

/** ISO do horário escolhido, ou mensagem de erro se fora da janela. */
export function validarOutroHorario(valor: string, agora = Date.now()): { iso: string } | { erro: string } {
  const t = valor ? deCampoDataHora(valor)?.getTime() ?? Number.NaN : Number.NaN
  if (!valor || !Number.isFinite(t)) return { erro: 'Informe o horário do cuidado.' }
  // Mesmo minuto de agora conta como agora (o campo não tem segundos).
  if (t > agora) return { erro: 'O horário não pode ser no futuro.' }
  if (t < agora - JANELA_OUTRO_HORARIO_MS) return { erro: 'Só é possível registrar até 24 horas para trás.' }
  return { iso: new Date(t).toISOString() }
}

// G4: a refeição é um cuidado do PAIS; pela descrição, o bloco já vem aberto.

// Atalhos de texto para o motivo; o campo continua livre e editável.
const SUGESTOES: Record<Exclude<ResultadoCuidado, 'executada'>, string[]> = {
  recusada: ['Residente recusou'],
  omitida: ['Residente ausente', 'Residente dormindo', 'Material indisponível'],
}

const OPCOES: { valor: ResultadoCuidado; Icone: typeof CircleCheck; classe: string }[] = [
  { valor: 'executada', Icone: CircleCheck, classe: 'border-brand-strong bg-brand-strong text-white hover:bg-brand-strong/90' },
  { valor: 'recusada', Icone: CircleX, classe: 'border-alerta/40 bg-card text-alerta-forte hover:bg-alerta-soft' },
  { valor: 'omitida', Icone: Ban, classe: 'border-input bg-card text-foreground hover:bg-muted' },
]

/**
 * UX-01A.1 — Registrar rápido de um cuidado do plantão.
 *
 * "Realizado" salva com um toque. "Recusado"/"Não realizado" revelam o motivo
 * (obrigatório, como no backend). Observação fica recolhida e nenhum campo de
 * texto recebe foco sozinho — o teclado só abre se a pessoa pedir. Em falha,
 * o diálogo continua aberto com o que foi informado.
 */
export function RegistrarCuidado({
  item,
  nomeResidente,
  onFechar,
  onSalvo,
  onFalha,
}: {
  item: PlantaoItem | null
  nomeResidente?: string
  onFechar: () => void
  onSalvo: (item: PlantaoItem) => void
  onFalha?: () => void
}) {
  return (
    <Dialog open={item !== null} onOpenChange={aberto => { if (!aberto) onFechar() }}>
      {item && (
        <DialogContent
          title="Registrar cuidado"
          focarConteudo
          className="max-sm:bottom-0 max-sm:left-0 max-sm:top-auto max-sm:max-h-[92vh] max-sm:w-full max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:rounded-b-none max-sm:pb-[max(1.5rem,env(safe-area-inset-bottom))]"
        >
          <Formulario key={item.registro_id} item={item} nomeResidente={nomeResidente} onSalvo={onSalvo} onFalha={onFalha} />
        </DialogContent>
      )}
    </Dialog>
  )
}

function Formulario({
  item,
  nomeResidente,
  onSalvo,
  onFalha,
}: {
  item: PlantaoItem
  nomeResidente?: string
  onSalvo: (item: PlantaoItem) => void
  onFalha?: () => void
}) {
  const [resultado, setResultado] = useState<ResultadoCuidado | null>(null)
  const [motivo, setMotivo] = useState('')
  const [observacao, setObservacao] = useState('')
  const [comObservacao, setComObservacao] = useState(false)
  const [outroHorario, setOutroHorario] = useState<string | null>(null)
  // E3.7 (D53), #417: "quanto comeu" só em refeição marcada na intervenção.
  const comPercentual = ehRefeicao(item)
  const [percentual, setPercentual] = useState<PercentualConsumido | null>(null)
  // S6.2 (#466): campos rápidos do tipo de cuidado (fralda, decúbito, banho); opcionais.
  const [detalhes, setDetalhes] = useState<Detalhes>({})
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState('')
  // E1.4 (#372): fora da janela de tolerância, a API pede justificativa.
  const [divergencias, setDivergencias] = useState<Divergencia[] | null>(null)
  const [justificativaDivergencia, setJustificativaDivergencia] = useState('')
  // S6.5 (#468): em "controle hídrico", atalho para o diálogo do balanço. São dois registros
  // separados (D16): o volume vai só para o balanço; o cuidado continua pedindo o resultado.
  const { pode } = usePermissoesOuPadrao()
  const atalhoLiquidos = item.tipo_cuidado === 'controle_hidrico' && pode('balanco_hidrico:registrar')
  const [liquidosAberto, setLiquidosAberto] = useState(false)
  const [medidas, setMedidas] = useState<MedidaRapida[]>([])
  const [liquidoSalvo, setLiquidoSalvo] = useState('')

  function abrirLiquidos() {
    setLiquidoSalvo('')
    setLiquidosAberto(true)
    // As medidas da casa vêm do consolidado; sem elas o diálogo fica só com mL.
    getBalanco(item.residente_id).then(c => setMedidas(c.medidas ?? [])).catch(() => setMedidas([]))
  }

  async function salvar(valor: ResultadoCuidado) {
    if (divergencias && !justificativaDivergencia.trim()) {
      setErro('Informe a justificativa.')
      return
    }
    if (valor !== 'executada' && !motivo.trim()) {
      setErro('Informe o motivo.')
      return
    }
    let ocorrido_em: string | undefined
    if (outroHorario !== null) {
      const v = validarOutroHorario(outroHorario)
      if ('erro' in v) {
        setErro(v.erro)
        return
      }
      ocorrido_em = v.iso
    }
    setSalvando(true)
    setErro('')
    try {
      await registrarCuidado(item, {
        resultado: valor, justificativa: motivo, observacao, ocorrido_em, percentual_consumido: percentual,
        detalhes: valor === 'executada' ? detalhesParaEnvio(item.tipo_cuidado, detalhes) : undefined,
        ...(divergencias ? { justificativa_divergencia: justificativaDivergencia } : {}),
      })
      onSalvo(item)
    } catch (e) {
      const pendentes = divergenciasPendentes(e)
      if (pendentes) {
        setDivergencias(pendentes)
        setResultado(valor)
        return
      }
      // Sem resposta (rede/servidor fora) vale a mensagem operacional; com resposta,
      // o motivo do backend (ex.: outro plantonista já registrou) é mais útil.
      const comResposta = Boolean((e as { response?: unknown })?.response)
      setErro(comResposta ? mensagemDeErro(e, FALHA) : FALHA)
      onFalha?.()
    } finally {
      setSalvando(false)
    }
  }

  function escolher(valor: ResultadoCuidado) {
    setErro('')
    if (valor === 'executada') {
      void salvar(valor)
      return
    }
    setResultado(valor)
  }

  const exigeMotivo = resultado !== null && resultado !== 'executada'

  return (
    <div className="space-y-4">
      <div className="rounded-lg bg-muted px-4 py-3">
        <div className="font-medium text-foreground">{rotuloDoItem(item)}</div>
        <div className="mt-0.5 text-sm text-muted-foreground">
          {/* Revalidação 16/12: sem o nome, nunca o identificador interno. */}
          {[nomeResidente, item.previsto_em ? formatDateTime(item.previsto_em) : null].filter(Boolean).join(' • ')}
        </div>
      </div>

      {/* G7: escolhido antes do resultado, porque "Realizado" salva com um toque. */}
      {outroHorario !== null ? (
        <div className="space-y-1">
          <label htmlFor="outro-horario-cuidado" className="block text-sm font-medium">
            Horário do cuidado <span className="text-muted-foreground">(até 24 h atrás)</span>
          </label>
          <div className="flex items-center gap-2">
            <input
              id="outro-horario-cuidado"
              type="datetime-local"
              className="input"
              min={paraCampoLocal(Date.now() - JANELA_OUTRO_HORARIO_MS)}
              max={paraCampoLocal(Date.now())}
              value={outroHorario}
              onChange={e => { setOutroHorario(e.target.value); setErro('') }}
            />
            <button type="button" onClick={() => { setOutroHorario(null); setErro('') }}
              className="min-h-[44px] shrink-0 px-2 text-sm font-medium text-muted-foreground hover:text-foreground">
              Usar agora
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setOutroHorario(paraCampoLocal(Date.now()))}
          className="inline-flex min-h-[44px] items-center gap-2 text-sm font-medium text-primary hover:underline"
        >
          <Clock className="size-4" aria-hidden="true" /> Registrar em outro horário
        </button>
      )}

      {/* G4: escolhido antes do resultado, porque "Realizado" salva com um toque. Opcional. */}
      {comPercentual ? (
        <div className="space-y-1">
          <div id="percentual-cuidado" className="text-sm font-medium">
            Quanto comeu? <span className="text-muted-foreground">(opcional)</span>
          </div>
          <div className="grid grid-cols-5 gap-2" role="group" aria-labelledby="percentual-cuidado">
            {PERCENTUAIS_CONSUMO.map(valor => (
              <button
                key={valor}
                type="button"
                aria-pressed={percentual === valor}
                onClick={() => { setPercentual(p => (p === valor ? null : valor)); setErro('') }}
                className={cn(
                  'min-h-[56px] rounded-xl border-2 text-base font-semibold transition-colors',
                  percentual === valor ? 'border-primary bg-brand-soft text-primary' : 'border-border text-foreground hover:bg-muted',
                )}
              >
                {valor}%
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {/* S6.2: também antes do resultado, porque "Realizado" salva com um toque. Opcional. */}
      <CamposDetalhesCuidado tipo={item.tipo_cuidado} valor={detalhes} onChange={d => { setDetalhes(d); setErro('') }} />

      {atalhoLiquidos && (
        <div className="space-y-1">
          <button type="button" onClick={abrirLiquidos} disabled={salvando}
            className="inline-flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl border-2 border-primary bg-card px-4 text-sm font-semibold text-primary hover:bg-accent">
            <Droplets className="size-5" aria-hidden="true" /> Registrar líquidos
          </button>
          {liquidoSalvo
            ? <p role="status" className="text-sm font-medium text-brand">{liquidoSalvo} Marque o resultado do cuidado abaixo.</p>
            : <p className="text-xs text-muted-foreground">Vai para o balanço hídrico. O cuidado continua pedindo o resultado.</p>}
          <RegistrarLiquido aberto={liquidosAberto ? 'entrada' : null} residenteId={item.residente_id} nomeResidente={nomeResidente}
            medidas={medidas} onFechar={() => setLiquidosAberto(false)}
            onSalvo={mensagem => { setLiquidosAberto(false); setLiquidoSalvo(mensagem) }} />
        </div>
      )}

      <div className="grid gap-2" role="group" aria-label="Resultado">
        {OPCOES.map(({ valor, Icone, classe }) => (
          <button
            key={valor}
            type="button"
            disabled={salvando}
            aria-pressed={valor === 'executada' ? undefined : resultado === valor}
            onClick={() => escolher(valor)}
            className={cn(
              'flex min-h-[56px] items-center gap-3 rounded-xl border-2 px-4 text-base font-semibold transition-colors disabled:opacity-60',
              classe,
              resultado === valor && 'ring-2 ring-primary ring-offset-2',
            )}
          >
            <Icone className="size-6 shrink-0" aria-hidden="true" />
            {valor === 'executada' && salvando ? 'Salvando…' : ROTULO_RESULTADO_CUIDADO[valor]}
          </button>
        ))}
      </div>

      {exigeMotivo && (
        <div className="space-y-2">
          <label htmlFor="motivo-cuidado" className="block text-sm font-medium">
            Motivo <span className="text-muted-foreground">(obrigatório)</span>
          </label>
          <div className="flex flex-wrap gap-2">
            {SUGESTOES[resultado].map(sugestao => (
              <button
                key={sugestao}
                type="button"
                onClick={() => { setMotivo(sugestao); setErro('') }}
                className={cn(
                  'min-h-[44px] rounded-full border px-4 text-sm',
                  motivo === sugestao ? 'border-primary bg-brand-soft text-primary' : 'border-border text-foreground hover:bg-muted',
                )}
              >
                {sugestao}
              </button>
            ))}
          </div>
          <input
            id="motivo-cuidado"
            className="input"
            placeholder="Ou descreva o motivo"
            value={motivo}
            onChange={e => setMotivo(e.target.value)}
          />
          <BotaoDitar rotulo="motivo" onTexto={t => setMotivo(m => (m.trim() ? `${m.trim()} ${t}` : t))} />
        </div>
      )}

      {comObservacao ? (
        <div className="space-y-1">
          <label htmlFor="observacao-cuidado" className="block text-sm font-medium">
            Observação <span className="text-muted-foreground">(opcional)</span>
          </label>
          <textarea
            id="observacao-cuidado"
            className="input min-h-[80px]"
            value={observacao}
            onChange={e => setObservacao(e.target.value)}
          />
          <BotaoDitar rotulo="observação" onTexto={t => setObservacao(o => (o.trim() ? `${o.trim()} ${t}` : t))} />
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setComObservacao(true)}
          className="inline-flex min-h-[44px] items-center gap-2 text-sm font-medium text-primary hover:underline"
        >
          <MessageSquarePlus className="size-4" aria-hidden="true" /> Adicionar observação
        </button>
      )}

      {divergencias && (
        <div role="alert" aria-label="Confira antes de registrar" className="space-y-2 rounded-card border border-alerta bg-alerta-soft p-3">
          <p className="text-sm font-semibold">Confira antes de registrar:</p>
          <ul className="list-disc space-y-1 pl-5 text-sm">{divergencias.map(d => <li key={d.chave}>{d.texto}</li>)}</ul>
          <label className="block text-sm font-medium" htmlFor="justificativa-divergencia-cuidado">Justificativa (obrigatória)</label>
          <textarea id="justificativa-divergencia-cuidado" className="input min-h-16 w-full" value={justificativaDivergencia}
            onChange={e => { setJustificativaDivergencia(e.target.value); setErro('') }} />
          {resultado === 'executada' && (
            <button type="button" onClick={() => void salvar('executada')} disabled={salvando || !justificativaDivergencia.trim()}
              className="btn-primary min-h-[48px] w-full disabled:opacity-60">
              {salvando ? 'Salvando…' : 'Registrar mesmo assim'}
            </button>
          )}
        </div>
      )}

      {erro && <div className="text-sm font-medium text-danger" role="alert">{erro}</div>}

      {exigeMotivo && (
        <button
          type="button"
          onClick={() => void salvar(resultado)}
          disabled={salvando}
          className="btn-primary min-h-[48px] w-full disabled:opacity-60"
        >
          {salvando ? 'Salvando…' : `Salvar como ${ROTULO_RESULTADO_CUIDADO[resultado].toLowerCase()}`}
        </button>
      )}
    </div>
  )
}
