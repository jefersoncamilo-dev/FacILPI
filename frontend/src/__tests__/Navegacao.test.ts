import { describe, expect, it } from 'vitest'
import {
  MODULOS,
  destinoDoSlugAntigo,
  itensVisiveis,
  moduloDaRota,
  moduloPorSlug,
  modulosVisiveis,
  type ModuloGrupo,
  type Pode,
} from '../components/shell/navegacao'

const com = (...chaves: string[]): Pode => chave => !chave || chaves.includes(chave)
/** Estado `indisponivel` do PermissoesContext: tudo que existe aparece. */
const tudo: Pode = () => true

const grupo = (id: string) => MODULOS.find(m => m.id === id) as ModuloGrupo
const ids = (pode: Pode) => modulosVisiveis(pode).map(m => m.id)
const destinosAtivos = () => MODULOS.flatMap(m =>
  m.tipo === 'link' ? [m.to] : m.itens.flatMap(i => (i.status === 'ativo' ? [i.to] : [])),
)

/**
 * Chaves que o menu lê, por perfil padrão, como a migration 059 deixa os
 * templates (extraídas de um banco descartável no head). Só as chaves que o
 * menu consulta; o backend continua decidindo cada rota.
 */
const PERFIS: Record<string, string[]> = {
  cuidador: ['agenda:ler', 'alertas:ler', 'escala:ler', 'intercorrencias:ler', 'passagem_plantao:ler', 'planos_cuidados:ler', 'plantao:ler', 'programacoes:ler', 'residentes:ler', 'sinais_vitais:ler'],
  enfermagem: ['agenda:ler', 'alertas:ler', 'avaliacoes:ler', 'escala:ler', 'estoque:ler', 'intercorrencias:ler', 'multidisciplinar.enfermagem:ler', 'passagem_plantao:ler', 'planos_cuidados:ler', 'plantao:ler', 'programacoes:ler', 'quartos_leitos:ler', 'residentes:ler', 'sinais_vitais:ler'],
  medico: ['agenda:ler', 'alertas:ler', 'avaliacoes:ler', 'escala:ler', 'intercorrencias:ler', 'multidisciplinar.enfermagem:ler', 'multidisciplinar.fisioterapia:ler', 'multidisciplinar.nutricao:ler', 'multidisciplinar.psicologia:ler', 'multidisciplinar.servico_social:ler', 'passagem_plantao:ler', 'planos_cuidados:ler', 'plantao:ler', 'residentes:ler', 'sinais_vitais:ler'],
  responsavel_tecnico: ['admissoes:ler', 'agenda:ler', 'alertas:ler', 'avaliacoes:ler', 'documentos:ler', 'escala:gerenciar', 'escala:ler', 'estoque:ler', 'funcionarios:ler', 'grau_dependencia:criar', 'intercorrencias:ler', 'multidisciplinar.enfermagem:ler', 'multidisciplinar.fisioterapia:ler', 'multidisciplinar.nutricao:ler', 'multidisciplinar.psicologia:ler', 'multidisciplinar.servico_social:ler', 'passagem_plantao:ler', 'planos_cuidados:aprovar', 'planos_cuidados:ler', 'plantao:ler', 'programacoes:ler', 'quartos_leitos:ler', 'residentes:ler', 'sinais_vitais:ler'],
  ilpi_admin: ['admissoes:ler', 'agenda:ler', 'alertas:ler', 'auditoria:ler', 'avaliacoes:ler', 'configuracoes:ler', 'documentos:ler', 'documentos:validar', 'escala:gerenciar', 'escala:ler', 'estoque:ler', 'financeiro:ler', 'funcionarios:ler', 'intercorrencias:ler', 'multidisciplinar.enfermagem:ler', 'multidisciplinar.fisioterapia:ler', 'multidisciplinar.nutricao:ler', 'multidisciplinar.psicologia:ler', 'multidisciplinar.servico_social:ler', 'passagem_plantao:ler', 'perfis:ler', 'planos_cuidados:ler', 'plantao:ler', 'programacoes:ler', 'quartos_leitos:ler', 'residentes:ler', 'sinais_vitais:ler'],
  administrativo: ['admissoes:ler', 'agenda:ler', 'alertas:ler', 'documentos:ler', 'escala:ler', 'estoque:ler', 'financeiro:ler', 'funcionarios:ler', 'quartos_leitos:ler', 'residentes:ler'],
  assistente_social: ['admissoes:ler', 'agenda:ler', 'alertas:ler', 'documentos:ler', 'multidisciplinar.servico_social:ler', 'planos_cuidados:ler', 'residentes:ler'],
  fisioterapeuta: ['agenda:ler', 'alertas:ler', 'avaliacoes:ler', 'multidisciplinar.fisioterapia:ler', 'planos_cuidados:ler', 'residentes:ler'],
  nutricionista: ['agenda:ler', 'alertas:ler', 'avaliacoes:ler', 'multidisciplinar.nutricao:ler', 'planos_cuidados:ler', 'residentes:ler'],
  psicologo: ['agenda:ler', 'alertas:ler', 'avaliacoes:ler', 'multidisciplinar.psicologia:ler', 'planos_cuidados:ler', 'residentes:ler'],
}
const doPerfil = (perfil: string) => com(...PERFIS[perfil])

describe('Pós-QA E5.1 — cinco grupos, com o prontuário no centro', () => {
  it('raiz: Início e Central de Alertas; depois os cinco grupos, na ordem', () => {
    expect(MODULOS.map(m => m.id)).toEqual([
      'inicio', 'alertas', 'plantao-agora', 'residentes', 'admissoes', 'coordenacao', 'gestao',
    ])
    expect(MODULOS.filter(m => m.tipo === 'grupo').map(m => m.label)).toEqual([
      'Plantão agora', 'Residentes e prontuário', 'Admissões', 'Coordenação', 'Gestão e configuração',
    ])
  })

  it.each([
    ['cuidador', ['inicio', 'alertas', 'plantao-agora', 'residentes']],
    ['enfermagem', ['inicio', 'alertas', 'plantao-agora', 'residentes']],
    ['medico', ['inicio', 'alertas', 'plantao-agora', 'residentes']],
    ['responsavel_tecnico', ['inicio', 'alertas', 'plantao-agora', 'residentes', 'admissoes', 'coordenacao']],
    ['ilpi_admin', ['inicio', 'alertas', 'plantao-agora', 'residentes', 'admissoes', 'coordenacao', 'gestao']],
    ['administrativo', ['inicio', 'alertas', 'residentes', 'admissoes', 'gestao']],
    ['assistente_social', ['inicio', 'alertas', 'residentes', 'admissoes']],
    ['fisioterapeuta', ['inicio', 'alertas', 'residentes']],
    ['nutricionista', ['inicio', 'alertas', 'residentes']],
    ['psicologo', ['inicio', 'alertas', 'residentes']],
  ])('%s vê só os grupos da matriz', (perfil, esperado) => {
    expect(ids(doPerfil(perfil))).toEqual(esperado)
  })

  it('a Cuidadora fica no grupo 1 (turno) e na lista de residentes, sem Coordenação nem Gestão', () => {
    const pode = doPerfil('cuidador')
    expect(itensVisiveis(grupo('plantao-agora'), pode).map(i => i.to)).toEqual(['/plantao', '/intercorrencias', '/sinais', '/cuidados', '/rotina', '/passagem'])
    expect(itensVisiveis(grupo('residentes'), pode).map(i => i.to)).toEqual(['/residentes'])
    // escala:ler e planos_cuidados:ler abririam itens, mas o grupo não é dela.
    expect(itensVisiveis(grupo('coordenacao'), pode)).toEqual([])
  })

  it('a RT abre Coordenação e não vê Gestão e configuração, mesmo lendo a equipe e o estoque', () => {
    const pode = doPerfil('responsavel_tecnico')
    expect(itensVisiveis(grupo('coordenacao'), pode).map(i => i.to)).toEqual(['/plano', '/avaliacoes', '/escala', '/passagem/historico', '/agenda', '/relatorios'])
    expect(itensVisiveis(grupo('gestao'), pode)).toEqual([])
  })

  it('cada especialista vê só os atendimentos da própria área', () => {
    const area = (perfil: string) => itensVisiveis(grupo('residentes'), doPerfil(perfil)).map(i => i.to)
    expect(area('fisioterapeuta')).toEqual(['/residentes', '/multidisciplinar/fisioterapia'])
    expect(area('nutricionista')).toEqual(['/residentes', '/multidisciplinar/nutricao'])
    expect(area('assistente_social')).toEqual(['/residentes', '/multidisciplinar/servico_social'])
  })

  it('o Administrativo tem Admissões e Gestão (equipe, estrutura, estoque, mensalidades)', () => {
    const pode = doPerfil('administrativo')
    expect(itensVisiveis(grupo('admissoes'), pode).map(i => i.to)).toEqual(['/admissoes', '/documentos'])
    expect(itensVisiveis(grupo('gestao'), pode).map(i => i.to)).toEqual(['/equipe', '/quartos', '/estoque', '/financeiro'])
  })

  it('Meu Plantão existe uma única vez, no grupo do plantão', () => {
    expect(destinosAtivos().filter(to => to === '/plantao')).toHaveLength(1)
    expect(itensVisiveis(grupo('plantao-agora'), tudo)[0].to).toBe('/plantao')
  })

  it('nenhuma URL de tela muda; a seleção de residente sai do menu e parte da ficha', () => {
    expect(destinosAtivos().sort()).toEqual([
      '/', '/admissoes', '/agenda', '/alertas', '/auditoria', '/avaliacoes', '/configuracoes', '/cuidados', '/documentos', '/equipe', '/escala', '/estoque', '/financeiro',
      '/intercorrencias',
      '/multidisciplinar/enfermagem', '/multidisciplinar/fisioterapia', '/multidisciplinar/nutricao', '/multidisciplinar/psicologia', '/multidisciplinar/servico_social',
      // E5.6: entra o histórico de passagens (grupo Coordenação); as demais seguem iguais.
      '/passagem', '/passagem/historico', '/plano', '/plantao', '/quartos', '/relatorios', '/residentes', '/rotina', '/sinais',
    ])
  })

  it('itens futuros nunca aparecem, nem com permissões indisponíveis', () => {
    expect(ids(tudo)).toEqual(['inicio', 'alertas', 'plantao-agora', 'residentes', 'admissoes', 'coordenacao', 'gestao'])
    for (const modulo of modulosVisiveis(tudo)) {
      if (modulo.tipo !== 'grupo') continue
      for (const item of itensVisiveis(modulo, tudo)) expect(item.status).toBe('ativo')
    }
    expect(itensVisiveis(grupo('residentes'), tudo).map(i => i.id)).not.toContain('estoque-residente')
  })

  it('grupo sem chave própria some, mesmo com chave de algum item', () => {
    expect(ids(com('sinais_vitais:ler'))).toEqual(['inicio'])
    expect(ids(com('sinais_vitais:ler', 'plantao:ler'))).toEqual(['inicio', 'plantao-agora'])
    expect(itensVisiveis(grupo('plantao-agora'), com('sinais_vitais:ler', 'plantao:ler')).map(i => i.id)).toEqual(['plantao', 'sinais', 'rotina'])
  })

  it('cada profissão é um domínio próprio, sem chave compartilhada', () => {
    const areas = grupo('residentes').itens.filter(i => i.status === 'ativo' && i.to.startsWith('/multidisciplinar/'))
    expect(areas.map(i => i.id)).toEqual(['fisioterapia', 'nutricao', 'psicologia', 'servico_social', 'enfermagem'])
    const chaves = areas.map(i => (i.status === 'ativo' ? i.permissao : undefined))
    expect(new Set(chaves).size).toBe(areas.length)
    areas.forEach((area, n) => expect(chaves[n]).toBe(`multidisciplinar.${area.id}:ler`))
  })

  it('G8: Passagem de Plantão usa passagem_plantao:ler, a chave do backend', () => {
    const passagem = itensVisiveis(grupo('plantao-agora'), tudo).find(i => i.id === 'passagem')
    expect(passagem?.permissao).toBe('passagem_plantao:ler')
  })
})

describe('UX-00A — rota atual e hubs', () => {
  it('detalhe herda o item pai e o módulo', () => {
    const atual = moduloDaRota('/residentes/abc')
    expect(atual?.modulo.id).toBe('residentes')
    expect(atual?.item?.to).toBe('/residentes')
    expect(moduloDaRota('/residentes/abc/medicacao')?.modulo.id).toBe('residentes')
    expect(moduloDaRota('/plano/xyz')?.modulo.id).toBe('coordenacao')
    expect(moduloDaRota('/escala')?.modulo.id).toBe('coordenacao')
  })

  it('Início só casa com a raiz exata', () => {
    expect(moduloDaRota('/')?.modulo.id).toBe('inicio')
    expect(moduloDaRota('/plantao')?.modulo.id).toBe('plantao-agora')
    expect(moduloDaRota('/residentesx')).toBeNull()
  })

  it('hub de grupo ativo resolve sem item; slug inválido, futuro ou de link não', () => {
    expect(moduloDaRota('/modulos/plantao-agora')).toMatchObject({ modulo: { id: 'plantao-agora' }, item: null })
    expect(moduloPorSlug('residentes')?.id).toBe('residentes')
    expect(moduloPorSlug('plantao')).toBeNull()
    expect(moduloPorSlug('alertas')).toBeNull()
    expect(moduloPorSlug('nao-existe')).toBeNull()
    expect(moduloPorSlug(undefined)).toBeNull()
  })

  it('grupo existente sem permissão continua resolvível (hub mostra "Sem acesso")', () => {
    const modulo = moduloPorSlug('gestao')
    expect(modulo).not.toBeNull()
    expect(itensVisiveis(modulo!, com())).toEqual([])
  })

  it('hubs antigos (links salvos) resolvem para o grupo novo', () => {
    expect(moduloPorSlug('cuidado')?.id).toBe('plantao-agora')
    expect(moduloPorSlug('assistencial')?.id).toBe('plantao-agora')
    expect(moduloPorSlug('multidisciplinar')?.id).toBe('residentes')
    expect(moduloPorSlug('medicamentos')?.id).toBe('gestao')
    expect(moduloPorSlug('farmacia')?.id).toBe('gestao')
    expect(moduloPorSlug('equipe')?.id).toBe('gestao')
    expect(moduloPorSlug('instituicao')?.id).toBe('gestao')
    expect(moduloPorSlug('configuracoes')?.id).toBe('gestao')
    expect(moduloPorSlug('relatorios')?.id).toBe('coordenacao')
  })

  it('revalidação E5.1: hub antigo vai para o grupo novo que o perfil vê', () => {
    // Enfermagem: sem Gestão, o antigo "Medicamentos" abre a ficha (medicação no prontuário).
    expect(destinoDoSlugAntigo('medicamentos', com('residentes:ler', 'estoque:ler'))).toBe('/modulos/residentes')
    expect(destinoDoSlugAntigo('medicamentos', com('configuracoes:ler', 'estoque:ler'))).toBe('/modulos/gestao')
    // Fisio: sem plantão nem Coordenação, o antigo "Cuidado" abre Residentes e prontuário.
    expect(destinoDoSlugAntigo('cuidado', com('residentes:ler', 'pia:ler'))).toBe('/modulos/residentes')
    expect(destinoDoSlugAntigo('cuidado', com('plantao:ler'))).toBe('/modulos/plantao-agora')
    // RT: o antigo "Equipe" (escala) abre Coordenação.
    expect(destinoDoSlugAntigo('equipe', com('escala:gerenciar', 'escala:ler'))).toBe('/modulos/coordenacao')
    // Nenhum grupo do hub antigo: fica no principal, que mostra "Sem acesso".
    expect(destinoDoSlugAntigo('equipe', com('residentes:ler'))).toBe('/modulos/gestao')
    // Módulo-link abre a própria tela; grupo atual e slug desconhecido não redirecionam.
    expect(destinoDoSlugAntigo('plantao', tudo)).toBe('/plantao')
    expect(destinoDoSlugAntigo('alertas', tudo)).toBe('/alertas')
    expect(destinoDoSlugAntigo('residentes', tudo)).toBeNull()
    expect(destinoDoSlugAntigo('nao-existe', tudo)).toBeNull()
  })
})
