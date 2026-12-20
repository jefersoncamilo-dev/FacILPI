import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import * as ToastPrimitive from '@radix-ui/react-toast'
import { cva } from 'class-variance-authority'
import { AlertCircle, CheckCircle2, Info, X, type LucideIcon } from 'lucide-react'
import { cn } from '../../lib/utils'

/**
 * Feedback visual padronizado (E3.1, decisão do PO de 18/12): todo
 * salvamento, edição ou cancelamento confirma o resultado com um aviso
 * curto, para ninguém clicar de novo achando que não salvou.
 *
 * Sobre o Radix Toast: o aviso não rouba o foco (quem está digitando
 * continua no campo), é anunciado ao leitor de tela por uma região
 * `aria-live` (educada no sucesso, imediata no erro), fecha com Esc,
 * com o botão ou deslizando, e F8 leva o foco à lista de avisos.
 *
 * Uso: `const { sucesso } = useToast(); sucesso('Agendamento salvo.')`.
 * O `ToastProvider` é montado uma vez, na raiz (`main.tsx`).
 */

export type ToastVariant = 'success' | 'error' | 'info'

export interface ToastOpcoes {
  title: string
  description?: string
  variant?: ToastVariant
  /** Em ms. Padrão: 6 s no sucesso/informação, 10 s no erro. */
  duration?: number
}

interface ToastItem extends ToastOpcoes {
  id: number
}

export interface ToastApi {
  toast: (opcoes: ToastOpcoes) => void
  sucesso: (title: string, description?: string) => void
  erro: (title: string, description?: string) => void
}

/** Até três avisos ao mesmo tempo; o mais antigo sai primeiro. */
const MAXIMO = 3
const DURACAO_PADRAO = 6000
const DURACAO_ERRO = 10000

const semProvider: ToastApi = { toast: () => {}, sucesso: () => {}, erro: () => {} }
const ToastContext = createContext<ToastApi>(semProvider)

/**
 * Sem o provider (um componente testado isolado, por exemplo), o hook não
 * quebra a tela: os avisos só não aparecem.
 */
export function useToast(): ToastApi {
  return useContext(ToastContext)
}

const toastVariants = cva(
  'pointer-events-auto relative flex w-full items-start gap-3 rounded-lg border p-4 pr-12 text-base shadow-lg ' +
    'data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:slide-in-from-top-2 sm:data-[state=open]:slide-in-from-bottom-2 ' +
    'data-[state=closed]:animate-out data-[state=closed]:fade-out-0 ' +
    'data-[swipe=move]:translate-x-[var(--radix-toast-swipe-move-x)] data-[swipe=cancel]:translate-x-0 data-[swipe=cancel]:transition-transform ' +
    'data-[swipe=end]:animate-out data-[swipe=end]:fade-out-0',
  {
    variants: {
      variant: {
        success: 'border-brand/30 bg-accent text-brand-ink',
        error: 'border-critico/30 bg-critico-soft text-critico-texto',
        info: 'border-info/30 bg-info-soft text-info',
      },
    },
    defaultVariants: { variant: 'success' },
  },
)

/** O ícone repete o sentido da cor: estado nunca só por cor. */
const icones: Record<ToastVariant, LucideIcon> = { success: CheckCircle2, error: AlertCircle, info: Info }

function Aviso({ item, aoFechar }: { item: ToastItem; aoFechar: () => void }) {
  const variant = item.variant ?? 'success'
  const Icone = icones[variant]
  return (
    <ToastPrimitive.Root
      // Erro interrompe o leitor de tela (assertive); sucesso espera a vez (polite).
      type={variant === 'error' ? 'foreground' : 'background'}
      duration={item.duration ?? (variant === 'error' ? DURACAO_ERRO : DURACAO_PADRAO)}
      onOpenChange={aberto => { if (!aberto) aoFechar() }}
      className={toastVariants({ variant })}
      data-variant={variant}
    >
      <Icone className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 space-y-0.5">
        <ToastPrimitive.Title className="font-semibold">{item.title}</ToastPrimitive.Title>
        {item.description && <ToastPrimitive.Description className="text-sm">{item.description}</ToastPrimitive.Description>}
      </div>
      <ToastPrimitive.Close
        aria-label="Fechar aviso"
        className="absolute right-1.5 top-1.5 inline-flex size-10 items-center justify-center rounded-full opacity-80 transition hover:bg-black/5 hover:opacity-100 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring"
      >
        <X className="size-5" aria-hidden="true" />
      </ToastPrimitive.Close>
    </ToastPrimitive.Root>
  )
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [itens, setItens] = useState<ToastItem[]>([])
  const sequencia = useRef(0)

  const toast = useCallback((opcoes: ToastOpcoes) => {
    const id = ++sequencia.current
    setItens(lista => [...lista.slice(-(MAXIMO - 1)), { ...opcoes, id }])
  }, [])
  const remover = useCallback((id: number) => setItens(lista => lista.filter(t => t.id !== id)), [])

  const api = useMemo<ToastApi>(() => ({
    toast,
    sucesso: (title, description) => toast({ title, description, variant: 'success' }),
    erro: (title, description) => toast({ title, description, variant: 'error' }),
  }), [toast])

  return (
    <ToastContext.Provider value={api}>
      {children}
      {/* `label` é o prefixo que o leitor de tela fala antes do aviso. */}
      <ToastPrimitive.Provider label="Aviso" swipeDirection="right">
        {itens.map(item => <Aviso key={item.id} item={item} aoFechar={() => remover(item.id)} />)}
        {/* Mobile: no topo, longe da navegação inferior. Desktop: canto inferior direito.
            A lista vazia não pode barrar cliques na tela; cada aviso reativa o ponteiro. */}
        <ToastPrimitive.Viewport
          label="Avisos ({hotkey})"
          className={cn(
            'pointer-events-none fixed inset-x-0 top-0 z-[100] m-0 flex max-h-screen list-none flex-col gap-2 p-4 outline-hidden',
            'sm:inset-x-auto sm:bottom-0 sm:right-0 sm:top-auto sm:w-full sm:max-w-md',
          )}
        />
      </ToastPrimitive.Provider>
    </ToastContext.Provider>
  )
}
