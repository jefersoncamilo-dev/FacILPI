import { Link } from 'react-router'
import { ArrowLeftRight } from 'lucide-react'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { AcessoNegado } from '../components/ui/states'
import { HistoricoPassagens as Lista } from '../components/plantao/PassagemPersistida'

/**
 * Pós-QA E5.6 (D59): histórico das passagens confirmadas, no grupo Coordenação.
 * Só leitura; a passagem segue indo para o próximo turno, como hoje (P29).
 */
export function HistoricoPassagens() {
  const { pode, status } = usePermissoesOuPadrao()
  if (status === 'ok' && !pode('passagem_plantao:ler')) return <AcessoNegado oque="o histórico de passagens" />
  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="font-display text-titulo-tela text-brand-ink">Histórico de passagens</h1>
        <p className="text-sm text-muted-foreground">
          Passagens de plantão já confirmadas, com quem entregou, quem recebeu e a situação atual de cada item.{' '}
          <Link to="/passagem" className="inline-flex items-center gap-1 font-semibold underline">
            <ArrowLeftRight className="size-3.5" aria-hidden="true" /> Passagem do turno
          </Link>
        </p>
      </div>
      <Lista />
    </div>
  )
}
