import { useEffect, useRef, type ReactNode } from 'react'
import { Lock } from 'lucide-react'
import { api } from '../services/api'
import { usePermissoesOuPadrao } from '../context/PermissoesContext'
import { EmptyState } from './ui/states'
import { Skeleton } from './ui/feedback'

/** Telas bloqueadas na entrada (E2.8) e a permissão que o backend exige delas. */
export const TELAS_PROTEGIDAS = { '/medicacao': 'prescricoes:ler', '/pia': 'pia:ler' } as const
export type TelaProtegida = keyof typeof TELAS_PROTEGIDAS

/** Negativa única de tela: mesma mensagem em toda rota bloqueada. */
export function AcessoNegado({ tela }: { tela?: string }) {
  return (
    <EmptyState icon={Lock} title="Sem acesso a esta tela"
                description={`Seu perfil não permite abrir ${tela ?? 'esta tela'}. Se precisar, peça ao gestor da instituição.`} />
  )
}

/**
 * #389 (E2.8): confere a permissão ANTES de montar a tela (nada é carregado) e,
 * negada, mostra a negativa e a registra na auditoria uma vez. O backend
 * continua decidindo cada chamada; aqui só não se abre a tela à toa.
 * Permissões indisponíveis não bloqueiam (o backend responde por si).
 */
export function RotaComPermissao({ tela, nome, children }: { tela: TelaProtegida; nome: string; children: ReactNode }) {
  const { status, pode } = usePermissoesOuPadrao()
  const negado = status === 'ok' && !pode(TELAS_PROTEGIDAS[tela])
  const registrado = useRef(false)

  useEffect(() => {
    if (!negado || registrado.current) return
    registrado.current = true
    api.post('/auditoria/negativa', { tela }).catch(() => { /* a negativa vale mesmo sem o registro */ })
  }, [negado, tela])

  if (status === 'carregando') return <Skeleton className="h-64 w-full rounded-card" />
  if (negado) return <AcessoNegado tela={nome} />
  return <>{children}</>
}
