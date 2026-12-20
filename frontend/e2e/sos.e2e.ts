import { expect, test } from '@playwright/test'
import { entrar, seed } from './apoio'

// #437 (Fase B, M4): "se necessário" (SOS) de ponta a ponta — prescrever e
// ativar, dar no Meu Plantão (com a divergência do intervalo mínimo pedindo
// justificativa), ver na Medicação com a etiqueta e corrigir pelo estorno.
const caminho = (url: string) => new URL(url).pathname

test('SOS: prescrever, dar no Meu Plantão, ver na Medicação e corrigir', async ({ page }) => {
  test.setTimeout(150_000)
  const maria = seed.residenteA.nome
  const remedio = 'Dipirona SOS E2E'
  const medicacao = `/residentes/${seed.residenteA.id}/medicacao`

  await test.step('cadastrar, prescrever e ativar o SOS', async () => {
    await entrar(page, seed.ilpiA.gestora)
    await page.goto(medicacao)
    const catalogo = page.getByRole('region', { name: 'Catálogo de medicamentos' })
    await catalogo.getByRole('button', { name: 'Cadastrar medicamento' }).click()
    const cadastro = page.getByRole('form', { name: 'Cadastrar medicamento' })
    await cadastro.getByLabel('Nome').fill(remedio)
    await cadastro.getByRole('button', { name: 'Cadastrar' }).click()
    await expect(cadastro).toBeHidden()

    await page.getByRole('button', { name: 'Nova prescrição' }).click()
    const nova = page.getByRole('form', { name: 'Nova prescrição' })
    await nova.getByLabel('Medicamento').selectOption({ label: remedio })
    await nova.getByLabel('Dose').fill('1')
    await nova.getByLabel('Unidade').fill('cp')
    await nova.getByLabel('Via').fill('oral')
    await nova.getByLabel('Se necessário', { exact: true }).check()
    await nova.getByLabel('Indicação (quando dar, como o prescritor orientou)').fill('Dor E2E')
    await nova.getByLabel('Intervalo mínimo entre doses (horas)').fill('6')
    await nova.getByLabel('Máximo de doses em 24 horas').fill('4')
    await nova.getByRole('button', { name: 'Salvar rascunho' }).click()

    const rascunho = page.getByRole('region', { name: 'Rascunhos' }).getByRole('article', { name: remedio })
    await rascunho.getByRole('button', { name: 'Ativar' }).click()
    await expect(rascunho.getByText('Sem horários: a dose é registrada quando for necessária (Dor E2E).')).toBeVisible()
    await rascunho.getByRole('button', { name: 'Confirmar' }).click()
    await expect(page.getByRole('region', { name: 'Ativas' }).getByRole('article', { name: remedio })).toBeVisible()

    const sos = page.getByRole('region', { name: 'Doses de hoje' }).getByRole('region', { name: 'Se necessário' })
    await expect(sos.getByRole('listitem').filter({ hasText: remedio })).toContainText('Nenhum registro ainda.')
  })

  await test.step('dar no Meu Plantão; a segunda dose diverge do intervalo e pede justificativa', async () => {
    await page.goto('/plantao')
    const sos = page.getByRole('region', { name: 'Se necessário' })
    const darAgora = sos.getByRole('button', { name: `Dar agora ${remedio} para ${maria}` })

    await darAgora.click()
    let dialogo = page.getByRole('dialog', { name: 'Registrar dose se necessário' })
    await dialogo.getByLabel('Motivo: por que agora (obrigatório)').fill('Queixa de dor E2E')
    let registro = page.waitForResponse(r => r.request().method() === 'POST' && caminho(r.url()) === '/api/administracoes/sob-demanda')
    // #481: "Quando" intocado vai com o instante do envio, não com o minuto cheio
    // de quando o diálogo abriu (antes, cruzar a virada do minuto dava 422).
    const antesDoEnvio = Date.now()
    await dialogo.getByRole('button', { name: 'Confirmar' }).click()
    const primeira = await registro
    expect(primeira.status()).toBe(201)
    const ocorrido = Date.parse(primeira.request().postDataJSON().ocorrido_em)
    expect(ocorrido).toBeGreaterThanOrEqual(antesDoEnvio - 2_000)
    expect(ocorrido).toBeLessThanOrEqual(Date.now() + 2_000)
    await expect(dialogo).toBeHidden()
    const item = sos.getByRole('listitem').filter({ hasText: remedio })
    await expect(item).toContainText(/Último registro: dada \d{2}:\d{2} por Gestora E2E A/)
    await expect(item).toContainText('Pode a partir de')
    await expect(item).toContainText('1 de 4 nas últimas 24 h')

    await darAgora.click()
    dialogo = page.getByRole('dialog', { name: 'Registrar dose se necessário' })
    await dialogo.getByLabel('Motivo: por que agora (obrigatório)').fill('Dor persistente E2E')
    registro = page.waitForResponse(r => r.request().method() === 'POST' && caminho(r.url()) === '/api/administracoes/sob-demanda')
    await dialogo.getByRole('button', { name: 'Confirmar' }).click()
    expect((await registro).status()).toBe(409)
    const aviso = dialogo.getByRole('alert', { name: 'Confira antes de registrar' })
    await expect(aviso).toContainText(/intervalo/i)
    await aviso.getByLabel('Justificativa (obrigatória)').fill('Dor intensa, enfermeira avaliou (E2E)')
    registro = page.waitForResponse(r => r.request().method() === 'POST' && caminho(r.url()) === '/api/administracoes/sob-demanda')
    await dialogo.getByRole('button', { name: 'Registrar mesmo assim' }).click()
    expect((await registro).status()).toBe(201)
    await expect(dialogo).toBeHidden()
    await expect(item).toContainText('2 de 4 nas últimas 24 h')
  })

  await test.step('na Medicação, as doses SOS têm a etiqueta e corrigir anula uma delas', async () => {
    await page.goto(medicacao)
    const doses = page.getByRole('region', { name: 'Doses de hoje' })
    const dadas = doses.getByRole('listitem').filter({ hasText: `${remedio} 1 cp` })
    await expect(dadas).toHaveCount(2)
    for (const dose of await dadas.all()) {
      await expect(dose.getByText('Se necessário', { exact: true })).toBeVisible()
      await expect(dose.getByText('Atrasada')).toHaveCount(0)
    }

    await dadas.last().getByRole('button', { name: /^Corrigir/ }).click()
    const correcao = page.getByRole('dialog', { name: 'Corrigir dose' })
    await expect(correcao.getByRole('button', { name: 'Não administrada' })).toHaveCount(0)
    await correcao.getByRole('button', { name: 'Anular registro' }).click()
    await correcao.getByLabel(/Motivo da correção/).fill('Registro em duplicidade (E2E)')
    await correcao.getByRole('button', { name: 'Salvar correção' }).click()
    await expect(correcao).toBeHidden()
    await expect(page.getByText('Registro anulado. A dose se necessário foi cancelada.')).toBeVisible()
    await expect(doses.getByRole('region', { name: 'Se necessário' }).getByRole('listitem').filter({ hasText: remedio }))
      .toContainText('1 de 4 nas últimas 24 h')
  })
})
