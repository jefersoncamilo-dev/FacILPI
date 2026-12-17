import {
  ArrowLeftRight,
  BarChart3,
  BedDouble,
  BellRing,
  Boxes,
  Brain,
  Briefcase,
  CalendarClock,
  ClipboardCheck,
  ClipboardList,
  FileText,
  HandHeart,
  HeartHandshake,
  HeartPulse,
  History,
  LayoutDashboard,
  LayoutGrid,
  NotebookPen,
  Package,
  Settings,
  Syringe,
  TriangleAlert,
  Activity,
  Apple,
  UserPlus,
  Users,
  UsersRound,
  type LucideIcon,
} from 'lucide-react'

/**
 * UX-00 (navegação + hubs): arquitetura de informação por MÓDULO.
 *
 * - Módulo `link`: destino único na raiz do menu (Início, Central de Alertas,
 *   Meu Plantão). Meu Plantão existe só aqui — nunca dentro de outro módulo.
 * - Módulo `grupo`: nome abre o hub (`/modulos/<id>`), itens são as telas.
 *
 * `status: 'futuro'` declara a arquitetura sem criar tela falsa: item ou
 * módulo futuro NUNCA é exibido (nem no menu, nem no hub), mesmo quando as
 * permissões estão indisponíveis. Ativar = trocar para `ativo` com rota real.
 *
 * `permissao` é a chave que a tela exige no backend; sem ela, o item some.
 * Isso orienta a interface, não autoriza — cada rota do backend decide.
 * `permissaoPlanejada` só documenta a chave prevista para um domínio futuro;
 * não é consultada nem concede nada.
 */
export type StatusNav = 'ativo' | 'futuro'

/** `pode` do PermissoesContext: sem chave, sempre pode. */
export type Pode = (chave?: string) => boolean

interface ItemBase {
  id: string
  label: string
  icon: LucideIcon
  /** Uma linha para o card do hub. */
  descricao: string
  /** Subtítulo dentro do grupo (ex.: Cuidado › "No turno" / "Planejamento"). */
  secao?: string
}

export interface ItemAtivo extends ItemBase {
  status: 'ativo'
  to: string
  permissao?: string
}

export interface ItemFuturo extends ItemBase {
  status: 'futuro'
  permissaoPlanejada?: string
}

export type ItemNav = ItemAtivo | ItemFuturo

interface ModuloBase {
  id: string
  label: string
  icon: LucideIcon
  status: StatusNav
}

export interface ModuloLink extends ModuloBase {
  tipo: 'link'
  to: string
  permissao?: string
}

export interface ModuloGrupo extends ModuloBase {
  tipo: 'grupo'
  /** Uma linha para o cabeçalho do hub. */
  descricao: string
  itens: ItemNav[]
  /**
   * Pós-QA E5.1: o grupo é de quem usa (ex.: Coordenação é da RT e do Gestor).
   * Com a lista, o grupo só aparece para quem tem ao menos uma destas chaves,
   * mesmo que outra chave abra algum item dele. Sem a lista, vale o item.
   */
  exigeAlguma?: string[]
}

export type ModuloNav = ModuloLink | ModuloGrupo

/** Domínio multidisciplinar futuro: cada profissão com chave própria, sem acesso cruzado. */
function dominioMultidisciplinar(id: string, label: string, icon: LucideIcon, descricao: string): ItemAtivo {
  return { id, label, icon, descricao, status: 'ativo', to: `/multidisciplinar/${id}`, permissao: `multidisciplinar.${id}:ler` }
}

/**
 * Pós-QA E5.1: cinco grupos, com o prontuário no centro.
 *
 * 1. Plantão agora: o turno (Cuidador, Enfermagem, Médico, RT de plantão).
 * 2. Residentes e prontuário: tudo da residente parte da ficha (abas Saúde,
 *    Medicação, Avaliações, Planos, Atendimentos, Social, Documentos, Agenda).
 *    No menu ficam só a lista e os atendimentos de cada área.
 * 3. Admissões: entradas e documentos (Administrativo, Serviço Social, RT).
 * 4. Coordenação: o que se aprova e organiza (RT e Gestor).
 * 5. Gestão e configuração: pessoas, estrutura e instituição (Gestor e
 *    Administrativo). A RT não vê.
 *
 * Quem vê cada grupo sai das chaves da sessão (matriz E2.0, `exigeAlguma`).
 * Nenhuma URL de tela mudou. Central de Alertas segue na raiz porque todos os
 * perfis a leem, inclusive os que não têm o grupo do plantão.
 */
export const MODULOS: ModuloNav[] = [
  // UX-NAV-1: seção "Hoje" — destinos do dia, na raiz.
  { tipo: 'link', id: 'inicio', label: 'Início', icon: LayoutDashboard, status: 'ativo', to: '/' },
  { tipo: 'link', id: 'alertas', label: 'Central de Alertas', icon: BellRing, status: 'ativo', to: '/alertas', permissao: 'alertas:ler' },
  {
    tipo: 'grupo',
    id: 'plantao-agora',
    label: 'Plantão agora',
    icon: ClipboardList,
    status: 'ativo',
    descricao: 'O turno: cuidados, sinais, intercorrências e passagem.',
    exigeAlguma: ['plantao:ler'],
    itens: [
      { id: 'plantao', label: 'Meu Plantão', icon: ClipboardList, status: 'ativo', to: '/plantao', permissao: 'plantao:ler', descricao: 'Cuidados e doses do seu turno.' },
      { id: 'intercorrencias', label: 'Intercorrências', icon: TriangleAlert, status: 'ativo', to: '/intercorrencias', permissao: 'intercorrencias:ler', descricao: 'Ocorrências abertas e acompanhamento.' },
      { id: 'sinais', label: 'Sinais Vitais', icon: HeartPulse, status: 'ativo', to: '/sinais', permissao: 'sinais_vitais:ler', descricao: 'Aferição rápida e histórico.' },
      { id: 'cuidados', label: 'Cuidados', icon: HandHeart, status: 'ativo', to: '/cuidados', permissao: 'programacoes:ler', descricao: 'Cuidados diários programados.' },
      // G8: mesma chave do backend (#125); todo template com plantao:ler também tem esta.
      { id: 'rotina', label: 'Rotina da ILPI', icon: LayoutGrid, status: 'ativo', to: '/rotina', permissao: 'plantao:ler', descricao: 'Rotina do turno de todos os residentes.' },
      { id: 'passagem', label: 'Passagem de Plantão', icon: ArrowLeftRight, status: 'ativo', to: '/passagem', permissao: 'passagem_plantao:ler', descricao: 'Resumo do turno para quem assume.' },
    ],
  },
  {
    tipo: 'grupo',
    id: 'residentes',
    label: 'Residentes e prontuário',
    icon: Users,
    status: 'ativo',
    descricao: 'A ficha de cada residente e os atendimentos de cada área.',
    itens: [
      { id: 'residentes', label: 'Residentes', icon: Users, status: 'ativo', to: '/residentes', permissao: 'residentes:ler', descricao: 'Lista e prontuário: saúde, medicação, avaliações, planos, social, documentos e agenda.' },
      { id: 'estoque-residente', label: 'Estoque do Residente', icon: Package, status: 'futuro', permissaoPlanejada: 'estoque_residente:ler', descricao: 'Itens pessoais e de consumo de cada residente.' },
      { ...dominioMultidisciplinar('fisioterapia', 'Fisioterapia', Activity, 'Atendimentos e evoluções da fisioterapia.'), secao: 'Atendimentos da equipe' },
      { ...dominioMultidisciplinar('nutricao', 'Nutrição', Apple, 'Atendimentos e evoluções da nutrição.'), secao: 'Atendimentos da equipe' },
      { ...dominioMultidisciplinar('psicologia', 'Psicologia', Brain, 'Atendimentos e acompanhamentos psicológicos.'), secao: 'Atendimentos da equipe' },
      { ...dominioMultidisciplinar('servico_social', 'Serviço Social', HeartHandshake, 'Atendimentos, família e acompanhamento social.'), secao: 'Atendimentos da equipe' },
      { ...dominioMultidisciplinar('enfermagem', 'Enfermagem', Syringe, 'Procedimentos e evoluções.'), secao: 'Atendimentos da equipe' },
    ],
  },
  {
    tipo: 'grupo',
    id: 'admissoes',
    label: 'Admissões',
    icon: UserPlus,
    status: 'ativo',
    descricao: 'Entradas em andamento e documentos aguardando validação.',
    exigeAlguma: ['admissoes:ler'],
    itens: [
      { id: 'admissoes', label: 'Admissões', icon: UserPlus, status: 'ativo', to: '/admissoes', permissao: 'admissoes:ler', descricao: 'Entradas em andamento e concluídas, etapa por etapa.' },
      { id: 'documentos', label: 'Documentos', icon: FileText, status: 'ativo', to: '/documentos', permissao: 'documentos:ler', descricao: 'Documentos dos residentes e validação.' },
    ],
  },
  {
    tipo: 'grupo',
    id: 'coordenacao',
    label: 'Coordenação',
    icon: ClipboardCheck,
    status: 'ativo',
    descricao: 'O que se aprova e organiza: planos, grau, escala e agenda.',
    exigeAlguma: ['planos_cuidados:aprovar', 'grau_dependencia:criar', 'documentos:validar', 'escala:gerenciar'],
    itens: [
      { id: 'plano', secao: 'Para aprovar', label: 'Planos de cuidados (PAIS)', icon: NotebookPen, status: 'ativo', to: '/plano', permissao: 'planos_cuidados:ler', descricao: 'PAIS em elaboração, revisão e aprovação.' },
      { id: 'avaliacoes', secao: 'Para aprovar', label: 'Avaliações e grau', icon: ClipboardCheck, status: 'ativo', to: '/avaliacoes', permissao: 'avaliacoes:ler', descricao: 'Avaliações e confirmação do grau de dependência.' },
      { id: 'escala', secao: 'Organização', label: 'Escala e dimensionamento', icon: CalendarClock, status: 'ativo', to: '/escala', permissao: 'escala:ler', descricao: 'Turnos, quem responde por cada área e equipe mínima.' },
      { id: 'historico-passagens', secao: 'Organização', label: 'Histórico de passagens', icon: History, status: 'ativo', to: '/passagem/historico', permissao: 'passagem_plantao:ler', descricao: 'Passagens de plantão já confirmadas.' },
      { id: 'agenda', secao: 'Organização', label: 'Agenda da instituição', icon: CalendarClock, status: 'ativo', to: '/agenda', permissao: 'agenda:ler', descricao: 'Consultas e compromissos de todos os residentes.' },
      { id: 'resumo', secao: 'Organização', label: 'Relatórios', icon: BarChart3, status: 'ativo', to: '/relatorios', permissao: 'residentes:ler', descricao: 'Residentes, intercorrências e medicação no período.' },
    ],
  },
  {
    tipo: 'grupo',
    id: 'gestao',
    label: 'Gestão e configuração',
    icon: Briefcase,
    status: 'ativo',
    descricao: 'Equipe, estrutura, estoque, mensalidades e dados da instituição.',
    exigeAlguma: ['configuracoes:ler', 'financeiro:ler', 'auditoria:ler', 'perfis:ler'],
    itens: [
      { id: 'funcionarios', label: 'Equipe', icon: UsersRound, status: 'ativo', to: '/equipe', permissao: 'funcionarios:ler', descricao: 'Ficha única de cada pessoa, acessos e perfis.' },
      { id: 'quartos', label: 'Quartos e Leitos', icon: BedDouble, status: 'ativo', to: '/quartos', permissao: 'quartos_leitos:ler', descricao: 'Estrutura, ocupação, leitos livres e ausências.' },
      { id: 'estoque', label: 'Medicamentos e estoque', icon: Boxes, status: 'ativo', to: '/estoque', permissao: 'estoque:ler', descricao: 'Saldo por lote, validade e movimentos.' },
      { id: 'mensalidades', label: 'Mensalidades', icon: FileText, status: 'ativo', to: '/financeiro', permissao: 'financeiro:ler', descricao: 'Controle manual de mensalidades por residente.' },
      { id: 'configuracoes', label: 'Configurações', icon: Settings, status: 'ativo', to: '/configuracoes', permissao: 'configuracoes:ler', descricao: 'Dados, contato, licença e fuso.' },
      { id: 'auditoria', label: 'Auditoria', icon: History, status: 'ativo', to: '/auditoria', permissao: 'auditoria:ler', descricao: 'Quem fez o quê e quando.' },
    ],
  },
]

/**
 * Hubs antigos (links salvos, favoritos) continuam abrindo e levam ao hub da
 * seção nova (UX-NAV-1 e pós-QA E5.1). Nenhuma URL de tela mudou.
 */
export const SLUGS_ANTIGOS: Record<string, string> = {
  assistencial: 'plantao-agora',
  cuidado: 'plantao-agora',
  multidisciplinar: 'residentes',
  farmacia: 'gestao',
  medicamentos: 'gestao',
  equipe: 'gestao',
  instituicao: 'gestao',
  relatorios: 'coordenacao',
  configuracoes: 'gestao',
}

/**
 * Revalidação 16/12 (E5.1): o hub antigo juntava telas que hoje estão em mais
 * de um grupo. Se o perfil não tem o grupo principal (ex.: Enfermagem com o
 * antigo "Medicamentos", que agora é Gestão), o endereço vai para o próximo
 * grupo que recebeu telas dele, em vez de parar em "Sem acesso".
 */
const DESTINOS_ALTERNATIVOS: Record<string, string[]> = {
  assistencial: ['coordenacao', 'residentes'],
  cuidado: ['coordenacao', 'residentes'],
  farmacia: ['residentes'],
  medicamentos: ['residentes'],
  equipe: ['coordenacao'],
  instituicao: ['coordenacao'],
  configuracoes: ['coordenacao'],
  relatorios: ['gestao'],
}

/** Módulos-link antigos que viraram item de grupo (Meu Plantão, no E5.1). */
const LINKS_ANTIGOS: Record<string, string> = { plantao: '/plantao' }

/** Endereço do hub de um módulo-grupo. */
export function rotaDoHub(modulo: ModuloGrupo): string {
  return `/modulos/${modulo.id}`
}

/**
 * Para onde vai `/modulos/:slug` quando o slug não é o de um grupo atual:
 * módulo-link (`plantao`, `alertas`) abre a própria tela; hub antigo abre o
 * primeiro grupo novo que o perfil vê, ou o principal (que mostra "Sem
 * acesso") se não vê nenhum. `null` quando não há o que redirecionar.
 */
export function destinoDoSlugAntigo(slug: string | undefined, pode: Pode): string | null {
  if (!slug) return null
  if (LINKS_ANTIGOS[slug]) return LINKS_ANTIGOS[slug]
  const link = MODULOS.find(m => m.tipo === 'link' && m.id === slug)
  if (link?.tipo === 'link' && link.status === 'ativo') return link.to
  const principal = SLUGS_ANTIGOS[slug]
  if (!principal) return null
  const candidatos = [principal, ...(DESTINOS_ALTERNATIVOS[slug] ?? [])]
  const visivel = candidatos.find(id => {
    const modulo = MODULOS.find(m => m.id === id)
    return modulo ? moduloVisivel(modulo, pode) : false
  })
  return `/modulos/${visivel ?? principal}`
}

/** E5.1: o grupo é de quem tem uma das chaves que o definem (sem lista, de todos). */
export function grupoDoPerfil(modulo: ModuloGrupo, pode: Pode): boolean {
  return !modulo.exigeAlguma || modulo.exigeAlguma.some(chave => pode(chave))
}

/** Itens do grupo que existem e que a sessão pode abrir. */
export function itensVisiveis(modulo: ModuloGrupo, pode: Pode): ItemAtivo[] {
  if (modulo.status !== 'ativo' || !grupoDoPerfil(modulo, pode)) return []
  return modulo.itens.filter((i): i is ItemAtivo => i.status === 'ativo' && pode(i.permissao))
}

/** Módulo aparece se existe e tem ao menos um destino permitido. */
export function moduloVisivel(modulo: ModuloNav, pode: Pode): boolean {
  if (modulo.status !== 'ativo') return false
  return modulo.tipo === 'link' ? pode(modulo.permissao) : itensVisiveis(modulo, pode).length > 0
}

export function modulosVisiveis(pode: Pode): ModuloNav[] {
  return MODULOS.filter(m => moduloVisivel(m, pode))
}

/**
 * Grupo ativo pelo slug do hub. `null` para slug desconhecido, módulo futuro
 * ou módulo-link (sem hub): a rota deve redirecionar. Grupo existente sem item
 * permitido NÃO vira `null` — o hub mostra "Sem acesso a este módulo".
 */
export function moduloPorSlug(slug: string | undefined): ModuloGrupo | null {
  const id = slug ? SLUGS_ANTIGOS[slug] ?? slug : slug
  const modulo = MODULOS.find(m => m.id === id)
  return modulo && modulo.tipo === 'grupo' && modulo.status === 'ativo' ? modulo : null
}

function casa(to: string, pathname: string): boolean {
  return to === '/' ? pathname === '/' : pathname === to || pathname.startsWith(`${to}/`)
}

/**
 * Módulo (e item) da rota atual; o detalhe herda o item pai. No hub,
 * `item` é `null`. Só considera destinos ativos.
 */
export function moduloDaRota(pathname: string): { modulo: ModuloNav; item: ItemAtivo | null } | null {
  const hub = /^\/modulos\/([^/]+)\/?$/.exec(pathname)
  if (hub) {
    const modulo = moduloPorSlug(hub[1])
    return modulo ? { modulo, item: null } : null
  }
  for (const modulo of MODULOS) {
    if (modulo.status !== 'ativo') continue
    if (modulo.tipo === 'link') {
      if (casa(modulo.to, pathname)) return { modulo, item: null }
      continue
    }
    for (const item of modulo.itens) {
      if (item.status === 'ativo' && casa(item.to, pathname)) return { modulo, item }
    }
  }
  return null
}
