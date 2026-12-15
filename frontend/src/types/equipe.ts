export interface Funcionario {
  id: string
  ilpi_id: string
  usuario_id: string | null
  nome: string
  cpf: string | null
  telefone: string | null
  email: string | null
  cargo: string | null
  profissao: string | null
  conselho_profissional: string | null
  numero_conselho: string | null
  uf_conselho: string | null
  situacao: 'ativo' | 'afastado' | 'inativo'
  senha_temporaria?: string | null
}

export interface FuncionarioCreate {
  nome: string
  cpf?: string
  telefone?: string
  email?: string
  cargo?: string
  profissao?: string
  conselho_profissional?: string
  numero_conselho?: string
  uf_conselho?: string
  criar_usuario?: boolean
  perfil_id?: string
}

export interface FuncionarioUpdate {
  nome?: string
  cpf?: string
  telefone?: string
  email?: string
  cargo?: string
  profissao?: string
  conselho_profissional?: string
  numero_conselho?: string
  uf_conselho?: string
}

export interface User {
  id: string
  nome: string
  email: string
  ativo: boolean
  is_superuser: boolean
  exige_troca_senha: boolean
  // #385 (E2.6): perfil ativo nesta ILPI (só na listagem de usuários).
  perfis?: { id: string; nome: string }[]
}

export interface UsuarioAdminCreate {
  nome: string
  email: string
  perfil_id?: string
}

export interface UsuarioAdminUpdate {
  nome?: string
}

export interface Perfil {
  id: string
  ilpi_id: string | null
  nome: string
  chave: string
  descricao: string | null
  escopo: 'global' | 'ilpi'
  situacao: 'ativo' | 'inativo'
}

export interface PerfilAdminCreate {
  nome: string
  chave: string
  descricao?: string
}

export interface Permissao {
  id: string
  modulo: string
  acao: string
  chave: string
  descricao: string | null
}

/** GET /perfis/{id}/permissoes (UX-10 / #98): o que o perfil tem de fato. */
export interface PerfilPermissoes {
  perfil_id: string
  permissoes: (Pick<Permissao, 'chave' | 'modulo' | 'acao' | 'descricao'> & { editavel: boolean })[]
  /** false: há permissão fora do catálogo local (o PUT local a apagaria) ou é o perfil do sistema. */
  editavel: boolean
  /** #367: clone de um perfil padrão (Administrativo, Cuidador, Enfermagem...). */
  perfil_padrao?: boolean
  /** #367: Gestor/Administrador da ILPI — tem tudo o que é concedível e não se edita. */
  perfil_sistema?: boolean
}

export interface ResetPasswordResponse {
  senha_temporaria: string
}

export const UF_VALIDAS = [
  'AC','AL','AP','AM','BA','CE','DF','ES','GO','MA','MT','MS',
  'MG','PA','PB','PR','PE','PI','RJ','RN','RS','RO','RR','SC',
  'SP','SE','TO',
] as const

export const REGULATED_PROFESSIONS = [
  'assistente social',
  'enfermeiro',
  'farmaceutico',
  'farmacêutico',
  'fisioterapeuta',
  'fonoaudiologo',
  'fonoaudiólogo',
  'medico',
  'médico',
  'nutricionista',
  'psicologo',
  'psicólogo',
  'terapeuta ocupacional',
] as const

// #385 (E2.6, D4): profissão em lista; o conselho vem da profissão. Espelha
// backend/src/application/profissoes.py, que é quem valida.
export const PROFISSOES: { nome: string; conselho: string | null }[] = [
  { nome: 'Cuidador(a)', conselho: null },
  { nome: 'Técnico(a) de enfermagem', conselho: 'COREN' },
  { nome: 'Auxiliar de enfermagem', conselho: 'COREN' },
  { nome: 'Enfermeiro(a)', conselho: 'COREN' },
  { nome: 'Médico(a)', conselho: 'CRM' },
  { nome: 'Fisioterapeuta', conselho: 'CREFITO' },
  { nome: 'Terapeuta ocupacional', conselho: 'CREFITO' },
  { nome: 'Nutricionista', conselho: 'CRN' },
  { nome: 'Psicólogo(a)', conselho: 'CRP' },
  { nome: 'Assistente social', conselho: 'CRESS' },
  { nome: 'Fonoaudiólogo(a)', conselho: 'CRFa' },
  { nome: 'Farmacêutico(a)', conselho: 'CRF' },
  { nome: 'Administrativo', conselho: null },
  { nome: 'Outra', conselho: null },
]

const RADICAIS: [string, string][] = [
  ['enferm', 'COREN'], ['tecnico de enfermagem', 'COREN'], ['tecnica de enfermagem', 'COREN'],
  ['auxiliar de enfermagem', 'COREN'], ['medic', 'CRM'], ['fisioterapeut', 'CREFITO'],
  ['terapeuta ocupacional', 'CREFITO'], ['nutricionist', 'CRN'], ['psicolog', 'CRP'],
  ['assistente social', 'CRESS'], ['fonoaudiolog', 'CRFa'], ['farmaceutic', 'CRF'],
]

/** Conselho exigido pela profissão (ignora acento, caixa e gênero); null se não regulamentada. */
export function conselhoDaProfissao(profissao: string | null | undefined): string | null {
  const nome = (profissao || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().split(/\s+/).filter(Boolean).join(' ')
  if (!nome) return null
  const achado = RADICAIS.find(([radical]) => nome.startsWith(radical) || ` ${nome}`.includes(` ${radical}`))
  return achado ? achado[1] : null
}
