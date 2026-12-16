import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { Layout } from '../components/Layout'
import { ModuleHub } from '../pages/ModuleHub'
import { api } from '../services/api'
import { contextApi } from '../services/context'
import { TOKEN_KEY, USER_KEY, CONTEXT_KEY } from '../types/context'

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }
})

vi.mock('../services/context', () => ({
  contextApi: {
    selectContext: vi.fn(),
    listInstitutions: vi.fn(async () => ({ data: [] })),
    listPerfis: vi.fn(async () => ({ data: [] })),
    permissoesDaSessao: vi.fn(),
  },
  resolveContextLabels: vi.fn(async (ctx: any) => ctx),
  logoutServidor: vi.fn(async () => ({ data: {} })),
}))

const mockPermissoes = vi.mocked(contextApi.permissoesDaSessao)

function jwt(payload: object): string {
  const b64 = (o: object) =>
    btoa(JSON.stringify(o)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  return `${b64({ alg: 'HS256' })}.${b64(payload)}.sig`
}

function seedSessao() {
  const exp = Math.floor(Date.now() / 1000) + 3600
  localStorage.setItem(TOKEN_KEY, jwt({ sub: 'u1', exp }))
  localStorage.setItem(USER_KEY, JSON.stringify({ id: 'u1', nome: 'gestora', email: 'gestora@ilpi.com' }))
  localStorage.setItem(CONTEXT_KEY, JSON.stringify({ scope: 'ilpi', ilpi_id: 'ilpi1' }))
}

function comPermissoes(permissoes: string[]) {
  mockPermissoes.mockResolvedValue({ data: { scope: 'ilpi', ilpi_id: 'ilpi1', permissoes } } as any)
}

function renderEm(rota: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[rota]}>
        <Layout>
          <Routes>
            <Route path="/" element={<p>tela início</p>} />
            <Route path="/modulos/:modulo" element={<ModuleHub />} />
            <Route path="/residentes" element={<p>tela residentes</p>} />
            <Route path="/residentes/:id" element={<p>tela prontuário</p>} />
            <Route path="/sinais" element={<p>tela sinais</p>} />
            <Route path="/plantao" element={<p>tela meu plantão</p>} />
          </Routes>
        </Layout>
      </MemoryRouter>
    </AuthProvider>,
  )
}

const principal = () => within(screen.getByRole('main'))
const menu = () => within(screen.getByRole('navigation', { name: 'Navegação principal' }))

/** Destinos dos cards do hub, na ordem exibida. */
async function cardsDoHub(titulo: string) {
  await principal().findByRole('heading', { level: 1, name: titulo })
  const lista = await principal().findByRole('list')
  return within(lista).getAllByRole('link').map(l => l.getAttribute('href'))
}

const TODAS = [
  'residentes:ler', 'admissoes:ler', 'documentos:ler', 'quartos_leitos:ler',
  'sinais_vitais:ler', 'intercorrencias:ler', 'plantao:ler', 'passagem_plantao:ler', 'avaliacoes:ler', 'planos_cuidados:ler',
]

const CONTAGEM_VAZIA = { critico: 0, atencao: 0, aviso: 0, alerta: 0, pendencia: 0, informativo: 0, atividade: 0, total: 0 }

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  vi.clearAllMocks()
  // A central de alertas é um store de módulo: sempre no formato real (vazia).
  vi.mocked(api.get).mockImplementation(async (url: string) =>
    url === '/central-alertas/'
      ? ({ data: { gerado_em: '2026-10-01T12:00:00Z', alertas: [], contagem: CONTAGEM_VAZIA } } as any)
      : ({ data: [] } as any),
  )
  seedSessao()
})

describe('UX-00C — hub do módulo', () => {
  it('acesso parcial: lista só as telas permitidas, cada card inteiro é o link', async () => {
    comPermissoes(['admissoes:ler', 'documentos:ler'])
    renderEm('/modulos/admissoes')

    expect(await cardsDoHub('Admissões')).toEqual(['/admissoes', '/documentos'])
    expect(principal().queryByRole('button', { name: /Abrir/ })).toBeNull()
    expect(principal().getByRole('link', { name: /Documentos/ }).textContent).toContain('Documentos dos residentes e validação.')
  })

  it('item futuro nunca aparece, nem com permissões indisponíveis', async () => {
    mockPermissoes.mockRejectedValue({ response: { status: 404, data: { detail: 'Not Found' } } })
    renderEm('/modulos/residentes')
    expect(await cardsDoHub('Residentes e prontuário')).toEqual([
      '/residentes', '/multidisciplinar/fisioterapia', '/multidisciplinar/nutricao', '/multidisciplinar/psicologia',
      '/multidisciplinar/servico_social', '/multidisciplinar/enfermagem',
    ])
    expect(principal().queryByText('Estoque do Residente')).toBeNull()
  })

  it('E5.1: hub antigo de Multidisciplinar abre Residentes e prontuário, sem áreas sem permissão', async () => {
    comPermissoes(TODAS)
    renderEm('/modulos/multidisciplinar')
    expect(await cardsDoHub('Residentes e prontuário')).toEqual(['/residentes'])
    for (const area of ['Fisioterapia', 'Nutrição', 'Psicologia', 'Serviço Social', 'Enfermagem']) {
      expect(screen.queryByText(area)).toBeNull()
    }
  })

  it('módulo válido sem item permitido mostra "Sem acesso a este módulo"', async () => {
    comPermissoes(['residentes:ler'])
    renderEm('/modulos/gestao')
    expect(await principal().findByText('Sem acesso a este módulo')).toBeTruthy()
    expect(principal().getByRole('link', { name: 'Voltar ao início' }).getAttribute('href')).toBe('/')
    expect(principal().queryByRole('list')).toBeNull()
    expect(menu().queryByRole('button', { name: 'Submenu de Gestão e configuração' })).toBeNull()
  })

  it('E5.1: hub antigo (Cuidado) leva ao grupo novo do plantão', async () => {
    comPermissoes(TODAS)
    renderEm('/modulos/cuidado')
    expect(await cardsDoHub('Plantão agora')).toEqual(['/plantao', '/intercorrencias', '/sinais', '/rotina', '/passagem'])
  })

  it('slug inválido ou futuro volta ao Início', async () => {
    comPermissoes(TODAS)
    renderEm('/modulos/nao-existe')
    expect(await principal().findByText('tela início')).toBeTruthy()
  })

  it('revalidação E5.1: módulo-link sem hub (/modulos/plantao) abre a própria tela', async () => {
    comPermissoes(TODAS)
    renderEm('/modulos/plantao')
    expect(await principal().findByText('tela meu plantão')).toBeTruthy()
  })

  it('revalidação E5.1: hub antigo sem o grupo principal abre o grupo novo que o perfil vê, não "Sem acesso"', async () => {
    // Perfil clínico sem Gestão: o antigo "Medicamentos" (hoje Gestão) abre a ficha.
    comPermissoes(TODAS)
    renderEm('/modulos/medicamentos')
    expect(await cardsDoHub('Residentes e prontuário')).toEqual(['/residentes'])
    expect(screen.queryByText('Sem acesso a este módulo')).toBeNull()
  })
})

describe('UX-00C — sidebar híbrida', () => {
  it('clique no nome do módulo abre o hub e expande o grupo', async () => {
    const user = userEvent.setup()
    comPermissoes(TODAS)
    renderEm('/')

    await user.click(await menu().findByRole('link', { name: 'Plantão agora' }))
    expect(await cardsDoHub('Plantão agora')).toEqual(['/plantao', '/intercorrencias', '/sinais', '/rotina', '/passagem'])
    expect(menu().getByRole('button', { name: 'Submenu de Plantão agora' }).getAttribute('aria-expanded')).toBe('true')
    expect(menu().getByRole('link', { name: 'Plantão agora' }).getAttribute('aria-current')).toBe('page')
  })

  it('chevron só expande/recolhe, sem navegar', async () => {
    const user = userEvent.setup()
    comPermissoes(TODAS)
    renderEm('/')

    const chevron = await menu().findByRole('button', { name: 'Submenu de Residentes e prontuário' })
    await user.click(chevron)
    expect(chevron.getAttribute('aria-expanded')).toBe('true')
    expect(principal().getByText('tela início')).toBeTruthy()
    await user.click(chevron)
    expect(chevron.getAttribute('aria-expanded')).toBe('false')
    expect(principal().getByText('tela início')).toBeTruthy()
  })

  it('deep links antigos continuam funcionando e destacam o item', async () => {
    comPermissoes(TODAS)
    renderEm('/residentes/abc')

    expect(await principal().findByText('tela prontuário')).toBeTruthy()
    expect((await menu().findByRole('button', { name: 'Submenu de Residentes e prontuário' })).getAttribute('aria-expanded')).toBe('true')
    const item = menu().getAllByRole('link', { name: 'Residentes' }).find(l => l.getAttribute('href') === '/residentes')
    expect(item?.getAttribute('aria-current')).toBe('page')
  })

  it('deep link de item relocado (/sinais) abre o grupo Plantão agora', async () => {
    comPermissoes(TODAS)
    renderEm('/sinais')
    expect(await principal().findByText('tela sinais')).toBeTruthy()
    expect((await menu().findByRole('button', { name: 'Submenu de Plantão agora' })).getAttribute('aria-expanded')).toBe('true')
  })
})

describe('UX-00D — navegação inferior e sessão restrita', () => {
  const rapida = () => within(screen.getByRole('navigation', { name: 'Navegação rápida' }))

  it('ordem Início · Alertas · Plantão · Residentes · Mais', async () => {
    comPermissoes(['alertas:ler', 'plantao:ler', 'residentes:ler'])
    renderEm('/')
    await rapida().findByRole('link', { name: /^Alertas/ })
    const destinos = [...screen.getByRole('navigation', { name: 'Navegação rápida' }).querySelectorAll('a, button')]
    expect(destinos.map(d => d.textContent?.replace(/\d+|:.*$/g, '').trim())).toEqual(['Início', 'Alertas', 'Plantão', 'Residentes', 'Mais'])
    expect(rapida().queryByRole('button', { name: 'Menu' })).toBeNull()
  })

  it('"Mais" abre o Sheet só com os módulos permitidos e fecha ao navegar', async () => {
    const user = userEvent.setup()
    comPermissoes(['plantao:ler', 'sinais_vitais:ler'])
    renderEm('/')

    const mais = await rapida().findByRole('button', { name: 'Mais' })
    expect(mais.getAttribute('aria-expanded')).toBe('false')
    await user.click(mais)
    const sheet = within(await screen.findByRole('dialog', { name: 'Menu de navegação' }))
    expect(mais.getAttribute('aria-expanded')).toBe('true')
    expect(sheet.getAllByRole('link').map(l => l.getAttribute('href')).filter(h => h?.startsWith('/modulos/'))).toEqual(['/modulos/plantao-agora'])

    await user.click(sheet.getByRole('link', { name: 'Plantão agora' }))
    expect(await cardsDoHub('Plantão agora')).toEqual(['/plantao', '/sinais', '/rotina'])
    expect(screen.queryByRole('dialog', { name: 'Menu de navegação' })).toBeNull()
  })

  it('só plantao:ler e sinais_vitais:ler: Plantão agora com o que essas chaves abrem e nada mais', async () => {
    comPermissoes(['plantao:ler', 'sinais_vitais:ler'])
    renderEm('/modulos/plantao-agora')

    expect(await cardsDoHub('Plantão agora')).toEqual(['/plantao', '/sinais', '/rotina'])
    const hrefs = menu().getAllByRole('link', { hidden: true }).map(l => l.getAttribute('href'))
    expect(hrefs).toEqual(['/', '/modulos/plantao-agora', '/plantao', '/sinais', '/rotina'])
    expect(menu().getAllByRole('button', { name: /^Submenu de/ }).map(b => b.getAttribute('aria-label'))).toEqual(['Submenu de Plantão agora'])
    expect(rapida().queryByRole('link', { name: /Residentes|Alertas/ })).toBeNull()
  })

  it('E5.1: só sinais_vitais:ler, sem o grupo do plantão: nenhum grupo no menu', async () => {
    comPermissoes(['sinais_vitais:ler'])
    renderEm('/')
    await principal().findByText('tela início')
    expect(menu().getAllByRole('link', { hidden: true }).map(l => l.getAttribute('href'))).toEqual(['/'])
    expect(menu().queryAllByRole('button', { name: /^Submenu de/ })).toEqual([])
  })

  it('só sinais_vitais:ler: hub de outro módulo mostra "Sem acesso"', async () => {
    comPermissoes(['sinais_vitais:ler'])
    renderEm('/modulos/residentes')
    expect(await principal().findByText('Sem acesso a este módulo')).toBeTruthy()
  })
})

describe('UX-NAV-1 — atalho da busca', () => {
  it('Ctrl+K abre a busca em qualquer tela; o botão também', async () => {
    const user = userEvent.setup()
    comPermissoes(['sinais_vitais:ler'])
    renderEm('/sinais')
    await principal().findByText('tela sinais')

    await user.keyboard('{Control>}k{/Control}')
    expect(await screen.findByRole('dialog', { name: 'Buscar' })).toBeTruthy()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Buscar' })).toBeNull()

    await user.click(screen.getAllByRole('button', { name: /Buscar residente ou tela/ })[0])
    expect(await screen.findByRole('dialog', { name: 'Buscar' })).toBeTruthy()
  })
})
