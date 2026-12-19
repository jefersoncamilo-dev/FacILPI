/**
 * #368 (D6): como o catálogo de permissões aparece na tela de perfil.
 *
 * Agrupa por ÁREA do menu (mesma ordem de `navegacao.ts`) e, dentro, por módulo
 * com nome legível. A chave técnica nunca vai para a tela: ela só identifica
 * o item. Isto organiza a interface, não autoriza — o backend decide o que é
 * concedível e aplica a anti-escalada.
 */
import { rotuloAcao, rotuloModulo } from './rotulos'

export interface ItemCatalogo {
  chave: string
  modulo: string
  acao: string
  descricao: string | null
}

export const AREAS = [
  { id: 'hoje', label: 'Hoje', descricao: 'Central de Alertas, Meu Plantão e passagem de plantão.' },
  { id: 'residentes', label: 'Residentes', descricao: 'Cadastro, família, entrada, acomodação e documentos.' },
  { id: 'cuidado', label: 'Cuidado', descricao: 'O que se faz no turno e o planejamento do cuidado.' },
  { id: 'medicamentos', label: 'Medicamentos e estoque', descricao: 'Prescrições, doses, administração e estoque.' },
  { id: 'equipe', label: 'Equipe', descricao: 'Pessoas, acessos, perfis e escala.' },
  { id: 'instituicao', label: 'Instituição', descricao: 'Mensalidades, auditoria e dados da instituição.' },
] as const

export type AreaId = (typeof AREAS)[number]['id']

/** Módulo (prefixo da chave) → área do menu. Módulo novo sem área cai em Instituição. */
const AREA_DO_MODULO: Record<string, AreaId> = {
  alertas: 'hoje', plantao: 'hoje', passagem_plantao: 'hoje',
  residentes: 'residentes', familiares: 'residentes', admissoes: 'residentes', quartos_leitos: 'residentes',
  ausencias: 'residentes', documentos: 'residentes', alergias: 'residentes', portal_familia: 'residentes',
  representacao_legal: 'residentes', anamnese_social: 'residentes', registro_violencia: 'residentes',
  programacoes: 'cuidado', ocorrencias: 'cuidado', execucoes: 'cuidado', sinais_vitais: 'cuidado',
  intercorrencias: 'cuidado', agenda: 'cuidado', balanco_hidrico: 'cuidado', avaliacoes: 'cuidado', grau_dependencia: 'cuidado', pia: 'cuidado',
  planos_cuidados: 'cuidado',
  'multidisciplinar.enfermagem': 'cuidado', 'multidisciplinar.fisioterapia': 'cuidado',
  'multidisciplinar.nutricao': 'cuidado', 'multidisciplinar.psicologia': 'cuidado',
  'multidisciplinar.servico_social': 'cuidado',
  medicamentos: 'medicamentos', prescricoes: 'medicamentos', doses_previstas: 'medicamentos',
  administracoes: 'medicamentos', estoque: 'medicamentos',
  funcionarios: 'equipe', usuarios: 'equipe', perfis: 'equipe', permissoes: 'equipe', escala: 'equipe',
  dimensionamento: 'equipe',
  financeiro: 'instituicao', auditoria: 'instituicao', configuracoes: 'instituicao', ilpis: 'instituicao',
}

/**
 * Módulos clínicos: registrar neles é ato assistencial. A tela marca essas
 * permissões com o selo "Clínica" e pede confirmação ao concedê-las.
 */
const MODULOS_CLINICOS = new Set([
  'alergias', 'avaliacoes', 'grau_dependencia', 'planos_cuidados', 'programacoes', 'ocorrencias', 'execucoes',
  'sinais_vitais', 'intercorrencias', 'prescricoes', 'administracoes', 'medicamentos', 'pia',
  'multidisciplinar.enfermagem', 'multidisciplinar.fisioterapia', 'multidisciplinar.nutricao',
  'multidisciplinar.psicologia', 'multidisciplinar.servico_social',
])

/** `multidisciplinar.fisioterapia:ler` → módulo `multidisciplinar.fisioterapia`, ação `ler`. */
export function moduloDaChave(chave: string): string {
  return chave.split(':')[0]
}

export function acaoDaChave(chave: string): string {
  return chave.split(':')[1] ?? chave
}

export function areaDoModulo(modulo: string): AreaId {
  return AREA_DO_MODULO[modulo] ?? 'instituicao'
}

export function ehClinica(item: Pick<ItemCatalogo, 'chave'>): boolean {
  return MODULOS_CLINICOS.has(moduloDaChave(item.chave)) && acaoDaChave(item.chave) !== 'ler'
}

/** Ordem das ações dentro do módulo: ver, cadastrar/registrar, editar; o resto depois, como vier. */
const ORDEM_ACOES = ['ler', 'criar', 'registrar', 'atualizar', 'gerenciar']
function ordemAcao(acao: string): number {
  const i = ORDEM_ACOES.indexOf(acao)
  return i < 0 ? ORDEM_ACOES.length : i
}

export interface GrupoModulo {
  modulo: string
  label: string
  itens: (ItemCatalogo & { label: string; clinica: boolean })[]
}

export interface GrupoArea {
  id: AreaId
  label: string
  descricao: string
  modulos: GrupoModulo[]
}

/** Agrupa o catálogo por área e módulo, na ordem do menu, sem a chave técnica nos rótulos. */
export function agruparPorArea(itens: ItemCatalogo[]): GrupoArea[] {
  const porModulo = new Map<string, GrupoModulo>()
  for (const item of itens) {
    const modulo = moduloDaChave(item.chave)
    let grupo = porModulo.get(modulo)
    if (!grupo) {
      grupo = { modulo, label: rotuloModulo(modulo), itens: [] }
      porModulo.set(modulo, grupo)
    }
    grupo.itens.push({ ...item, label: rotuloAcao(acaoDaChave(item.chave)), clinica: ehClinica(item) })
  }
  const ordemModulos = Object.keys(AREA_DO_MODULO)
  return AREAS.map(area => ({
    ...area,
    modulos: [...porModulo.values()]
      .filter(g => areaDoModulo(g.modulo) === area.id)
      .sort((a, b) => {
        const ia = ordemModulos.indexOf(a.modulo), ib = ordemModulos.indexOf(b.modulo)
        return (ia < 0 ? 999 : ia) - (ib < 0 ? 999 : ib) || a.label.localeCompare(b.label)
      })
      .map(g => ({ ...g, itens: [...g.itens].sort((a, b) => ordemAcao(acaoDaChave(a.chave)) - ordemAcao(acaoDaChave(b.chave))) })),
  })).filter(area => area.modulos.length > 0)
}

/** Chave do perfil novo a partir do nome: sem acento, minúscula, com sublinhado. */
export function chaveDoNome(nome: string): string {
  return nome
    .normalize('NFD').replace(/[̀-ͯ]/g, '')
    .toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '')
    .slice(0, 100)
}

/** Perfis padrão que toda ILPI recebe (#367). Só apresentação: o backend é a fonte. */
const PERFIS_PADRAO = new Set([
  'ilpi_admin', 'administrativo', 'cuidador', 'enfermagem', 'medico', 'responsavel_tecnico',
  'fisioterapeuta', 'nutricionista', 'psicologo', 'assistente_social',
])
export const PERFIL_SISTEMA = 'ilpi_admin'

export function ehPerfilPadrao(chave: string): boolean {
  return PERFIS_PADRAO.has(chave)
}

/** R1: o perfil do sistema aparece como Gestor / Administrador da ILPI. */
export function nomeDoPerfil(perfil: { chave: string; nome: string }): string {
  return perfil.chave === PERFIL_SISTEMA ? 'Gestor / Administrador da ILPI' : perfil.nome
}

export function descricaoDoPerfil(perfil: { chave: string; descricao: string | null }): string | null {
  return perfil.chave === PERFIL_SISTEMA ? 'Acesso a tudo o que está disponível no sistema. Não é editado.' : perfil.descricao
}
