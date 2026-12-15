import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { HeartHandshake } from 'lucide-react'
import { usePermissoesOuPadrao } from '../../context/PermissoesContext'
import { formatDateTime, mensagemDeErro } from '../../services/api'
import { atendimentosApi, type Atendimento } from '../../services/multidisciplinar'
import { AnamneseSocial } from './AnamneseSocial'
import { FamiliaresResidente } from './FamiliaresResidente'
import { RegistroViolencia } from './RegistroViolencia'
import { RepresentacaoLegal } from './RepresentacaoLegal'

/**
 * Pós-QA E4.4: aba "Social e família" da ficha. Reúne os mesmos cartões de
 * outras telas (uma fonte só): familiares, representação legal, anamnese
 * social e os atendimentos do Serviço Social. Cada cartão some sem a chave.
 * E4.5: o registro restrito de violência fica por último e só abre a pedido
 * (cada leitura é auditada).
 */
export function SocialFamilia({ residenteId }: { residenteId: string }) {
  return (
    <div className="space-y-4">
      <FamiliaresResidente residenteId={residenteId} />
      <RepresentacaoLegal residenteId={residenteId} />
      <AnamneseSocial residenteId={residenteId} />
      <AtendimentosServicoSocial residenteId={residenteId} />
      <RegistroViolencia residenteId={residenteId} />
    </div>
  )
}

const RECENTES = 5

function AtendimentosServicoSocial({ residenteId }: { residenteId: string }) {
  const { pode, status } = usePermissoesOuPadrao()
  const podeLer = status !== 'carregando' && status !== 'sem_provider' && pode('multidisciplinar.servico_social:ler')
  const [itens, setItens] = useState<Atendimento[] | null>(null)
  const [erro, setErro] = useState('')

  useEffect(() => {
    if (!podeLer) return
    setErro('')
    atendimentosApi.doResidente('servico_social', residenteId).then(setItens)
      .catch(e => setErro(mensagemDeErro(e, 'Não foi possível carregar os atendimentos do Serviço Social.')))
  }, [podeLer, residenteId])

  if (!podeLer) return null
  const recentes = itens?.slice(0, RECENTES) ?? []

  return (
    <section className="card space-y-3 p-4" aria-label="Atendimentos do Serviço Social">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-titulo-cartao text-brand-ink">
          <HeartHandshake className="size-4 text-muted-foreground" aria-hidden="true" /> Atendimentos do Serviço Social
        </h2>
        <Link to="/multidisciplinar/servico_social" className="inline-flex min-h-[44px] items-center text-sm font-medium text-primary">
          Abrir atendimentos
        </Link>
      </div>
      {erro ? <p role="alert" className="text-sm text-critico-texto">{erro}</p>
        : !itens ? <p className="text-sm text-muted-foreground">Carregando…</p>
        : !recentes.length ? <p className="text-sm text-muted-foreground">Nenhum atendimento registrado.</p>
        : (
          <ul className="space-y-2">
            {recentes.map(a => (
              <li key={a.id} className="rounded-lg bg-muted px-3 py-2 text-sm">
                <p className="text-xs text-muted-foreground">{formatDateTime(a.ocorrido_em)} · {a.autor_nome}</p>
                <p className={a.estornado_em ? 'whitespace-pre-wrap line-through' : 'whitespace-pre-wrap'}>{a.evolucao}</p>
                {a.estornado_em && <p className="text-xs text-muted-foreground">Estornado: {a.motivo_estorno}</p>}
              </li>
            ))}
          </ul>
        )}
      {itens && itens.length > RECENTES && (
        <p className="text-xs text-muted-foreground">Mostrando os {RECENTES} mais recentes de {itens.length}.</p>
      )}
    </section>
  )
}
