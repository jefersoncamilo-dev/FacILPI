import { expect, test } from '@playwright/test'
import { entrar, seed } from './apoio'

// Fluxo crítico: Residente → Admissão → PAIS → Rotina → Medicação →
// Intercorrências → Prontuário → Meu Plantão → Passagem. Uma história só, em
// passos, porque cada etapa depende do que a anterior gravou.
// Seletores por papel e texto: resistem ao redesenho visual.
const caminho = (url: string) => new URL(url).pathname

test('fluxo crítico da gestora até a passagem recebida', async ({ page, browser }) => {
  test.setTimeout(180_000)
  const maria = seed.residenteA.nome
  const intercorrencia = 'Queda sem lesão E2E'
  const observacao = 'Maria agitada no fim da tarde (E2E)'

  await test.step('login e residente', async () => {
    await entrar(page, seed.ilpiA.gestora)
    await page.goto('/residentes')
    await page.getByRole('link', { name: new RegExp(maria) }).click()
    await expect(page.getByRole('heading', { level: 1, name: maria })).toBeVisible()
  })

  await test.step('admissão avança de etapa', async () => {
    await page.goto('/admissoes')
    await page.getByRole('link', { name: new RegExp(seed.admissaoA.residente) }).click()
    const etapa = page.getByRole('region', { name: 'Etapa atual' })
    await expect(etapa.getByRole('heading', { name: 'Pré-cadastro' })).toBeVisible()
    await etapa.getByRole('button', { name: 'Avançar para Triagem' }).click()
    await expect(etapa.getByRole('heading', { name: 'Triagem' })).toBeVisible()
  })

  await test.step('PAIS vigente', async () => {
    await page.goto('/plano')
    await page.getByRole('link', { name: new RegExp(`${maria}.*Vigente`) }).click()
    await expect(page.getByRole('region', { name: 'Intervenções' })).toContainText(seed.planoA.intervencao)
  })

  await test.step('rotina programada a partir do PAIS', async () => {
    await page.goto('/cuidados')
    await expect(page.getByRole('region', { name: maria })).toContainText(seed.planoA.intervencao)
  })

  await test.step('medicação ativa e doses de hoje', async () => {
    await page.goto(`/residentes/${seed.residenteA.id}/medicacao`)
    await expect(page.getByRole('region', { name: 'Ativas' }).getByRole('article', { name: seed.medicamento })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Doses de hoje' }).getByRole('listitem')).not.toHaveCount(0)
  })

  await test.step('registrar intercorrência no prontuário', async () => {
    await page.goto(`/residentes/${seed.residenteA.id}`)
    // UX-NAV-3: o registro na ficha é o menu "+ Registrar", com o residente fixo.
    await page.getByRole('button', { name: '+ Registrar' }).click()
    await page.getByRole('menuitem', { name: 'Intercorrência' }).click()
    const dialogo = page.getByRole('dialog', { name: 'Registrar intercorrência' })
    // #438: a categoria é escolha obrigatória; o texto vira "Descrição curta".
    await dialogo.getByRole('radio', { name: 'Queda' }).check()
    await dialogo.getByRole('textbox', { name: 'Descrição curta' }).fill(intercorrencia)
    await dialogo.getByRole('combobox', { name: 'Gravidade' }).selectOption({ label: 'Moderada' })
    await dialogo.getByRole('button', { name: 'Registrar' }).click()
    await expect(dialogo).toBeHidden()
    await expect(page.getByRole('status').filter({ hasText: 'Intercorrência registrada.' })).toBeVisible()
    // UX-NAV-3: a aba Hoje recarrega após o registro e já mostra a intercorrência aberta.
    await expect(page.getByRole('region', { name: 'O que está previsto' })).toContainText(intercorrencia)
    // O cartão do resumo não se atualiza sozinho após o registro (achado do E2E,
    // fora do escopo): o recarregamento prova a persistência e a repercussão.
    await page.reload()
    await page.getByRole('tab', { name: 'Resumo' }).click()
    await expect(page.getByRole('region', { name: 'Intercorrências abertas' })).toContainText(intercorrencia)
  })

  await test.step('prontuário: linha do tempo', async () => {
    await page.getByRole('tab', { name: 'Linha do tempo' }).click()
    await expect(page.getByRole('tabpanel', { name: 'Linha do tempo' })).toContainText(intercorrencia)
  })

  await test.step('Meu Plantão: iniciar, registrar cuidado e administração', async () => {
    await page.goto('/plantao')
    const turno = page.getByRole('region', { name: 'Meu turno' })
    const area = turno.getByRole('checkbox', { name: seed.area })
    if (await area.count()) await area.check()
    await turno.getByRole('button', { name: 'Iniciar plantão' }).click()
    await expect(turno.getByText('Você não está em plantão')).toBeHidden()

    await page.getByRole('button', { name: 'Registrar', exact: true }).first().click()
    const cuidado = page.getByRole('dialog', { name: 'Registrar cuidado' })
    await cuidado.getByRole('button', { name: 'Realizado', exact: true }).click()
    await expect(cuidado).toBeHidden()

    await page.getByRole('button', { name: 'Registrar administração' }).first().click()
    const dose = page.getByRole('dialog', { name: 'Registrar administração' })
    await expect(dose.getByRole('combobox', { name: 'Resultado' })).toHaveValue(/.+/)
    await dose.getByRole('combobox', { name: 'Resultado' }).selectOption({ label: 'Administrada' })
    // Campo de quantidade ainda sem rótulo acessível (achado do E2E): o único spinbutton do diálogo.
    await dose.getByRole('spinbutton').fill('1')
    // #351: a fila vai de 24 h atrás a 24 h à frente, então a dose diária do seed aparece hoje e,
    // passado o horário de hoje, também amanhã. Quantas doses há depende do relógio; o que não
    // depende é a dose registrada sair da fila. A fila só recarrega depois do registro.
    const registro = page.waitForResponse(r => r.request().method() === 'POST' && caminho(r.url()) === '/api/administracoes/')
    const fila = page.waitForResponse(r => r.request().method() === 'GET' && caminho(r.url()) === '/api/plantao/')
    await dose.getByRole('button', { name: 'Confirmar' }).click()
    await expect(dose).toBeHidden()
    const enviado = await registro
    expect(enviado.status()).toBe(201)
    const doseRegistrada = enviado.request().postDataJSON().dose_prevista_id
    const pendentes = ((await (await fila).json()) as { origem: string; registro_id: string }[])
      .filter(i => i.origem === 'medicacao')
    expect(pendentes.map(i => i.registro_id)).not.toContain(doseRegistrada)
    await expect(page.getByRole('button', { name: 'Registrar administração' })).toHaveCount(pendentes.length)
  })

  await test.step('passagem entregue', async () => {
    await page.goto('/passagem')
    const passar = page.getByRole('region', { name: 'Passar plantão' })
    await passar.getByRole('button', { name: 'Preparar passagem' }).click()
    await passar.getByRole('textbox', { name: 'Observação' }).fill(observacao)
    await passar.getByRole('button', { name: 'Adicionar observação' }).click()
    await expect(passar.getByRole('list', { name: 'Observações' })).toContainText(observacao)
    await passar.getByRole('button', { name: 'Entregar passagem' }).click()
    await expect(passar.getByRole('alert').or(passar.getByRole('status'))).toContainText('Passagem entregue')
  })

  await test.step('colega da mesma ILPI recebe a passagem', async () => {
    const contexto = await browser.newContext()
    const colega = await contexto.newPage()
    await entrar(colega, seed.ilpiA.colega)
    await colega.goto('/passagem')
    const receber = colega.getByRole('region', { name: 'Passagens a receber' })
    await expect(receber).toContainText(observacao)
    await receber.getByRole('button', { name: 'Confirmar recebimento' }).click()
    await expect(receber).toContainText('Nenhuma passagem aguardando recebimento.')
    await contexto.close()
  })
})
