import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { signIn, capture } from './helpers'
const button = (p: Page, name: string) =>
  p.getByRole('button', { name, exact: true })
const image = {
  name: 'photo.png',
  mimeType: 'image/png',
  buffer: readFileSync('public/icons/favicon-192x192.png'),
}
test.beforeEach(async ({ page }) => {
  await signIn(page, 'student', '/practice')
})
test('photo cancel, invalid files, unreadable fixture and explicit correction', async ({
  page,
}) => {
  await expect(page.getByText('Upload Image')).toBeVisible()
  await expect(page.getByText('Take Photo')).toBeHidden()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByText('Take Photo')).toBeVisible()
  const camera = page.locator('input[capture]')
  const changes: string[] = []
  page.on('request', (req) => {
    if (/(__fixtures\/(save|check|submit))/.test(req.url()))
      changes.push(req.url())
  })
  const line = page.getByLabel('Line 1', { exact: true })
  await line.fill('Keep me')
  await camera.dispatchEvent('cancel')
  await camera.setInputFiles({ ...image, buffer: Buffer.from('invalid') })
  await expect(page.getByRole('alert')).toContainText('valid JPEG')
  await camera.setInputFiles({ ...image, name: 'blur.png' })
  await button(page, 'Extract text').click()
  await expect(page.getByRole('alert')).toContainText('clearer')
  await page.keyboard.press('Escape')
  await expect(line).toHaveValue('Keep me')
  await camera.setInputFiles(image)
  await button(page, 'Extract text').click()
  await expect(page.locator('mark')).toHaveText('1l')
  await expect(button(page, 'Check steps')).toBeDisabled()
  await page.getByLabel('Extracted problem').fill('2x+3=11')
  await button(page, 'Confirm text').click()
  await expect(page.locator('.question p')).toHaveText('2x+3=11')
  await expect(line).toHaveValue('Keep me')
  expect(changes).toEqual([])
})
test('sign error and correction, language, unsupported, unsaved guard, save and resume', async ({
  page,
}) => {
  await button(page, 'Linear').click()
  await button(page, 'Check steps').click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 2')
  await expect(page.locator('.wrong')).toHaveCount(1)
  await expect(button(page, 'Answer locked')).toBeDisabled()
  const second = page.locator('.working input').nth(1)
  await second.fill('2x=8')
  await expect(page.locator('.wrong')).toHaveCount(0)
  await page.locator('.language select').selectOption('hi')
  await expect(second).toHaveValue('2x=8')
  await button(page, 'चरण जाँचें').click()
  await expect(page.getByText('ये चरण सही हैं।')).toBeVisible()
  await page.locator('.language select').selectOption('en')
  await second.press('Enter')
  await expect(page.getByLabel('Line 3', { exact: true })).toBeFocused()
  await page.getByLabel('Line 3', { exact: true }).fill('unknown')
  await button(page, 'Check steps').click()
  await expect(page.getByText(/could not be verified/)).toBeVisible()
  await button(page, 'Remove line 3').click()
  await page.getByText('History').click()
  await button(page, 'Keep editing').click()
  await button(page, 'Save').click()
  await expect(page.getByText('Saved', { exact: true })).toBeVisible()
  await page.getByText('History').click()
  await page
    .locator('.list-item')
    .filter({ hasText: '2x+3=11' })
    .first()
    .click()
  await expect(second).toHaveValue('2x=8')
})
test('quadratic sample, denied and authorized reveal, editing relocks', async ({
  page,
}) => {
  await button(page, 'Quadratic').click()
  await button(page, 'Check steps').click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 3')
  await capture(page, 'quadratic')
  await button(page, 'Next hint').click()
  await page.route(
    '**/__fixtures/reveal/*',
    (route) => route.fulfill({ status: 403 }),
    { times: 1 },
  )
  await button(page, 'Request answer').click()
  await expect(page.getByRole('alert')).toContainText('Access denied')
  await expect(button(page, 'Answer locked')).toBeDisabled()
  await button(page, 'Check steps').click()
  await button(page, 'Request answer').click()
  await expect(page.locator('strong.math')).toBeVisible()
  await page.locator('.working input').last().fill('x(x-2)-3(x-2)=0')
  await expect(page.locator('strong.math')).toHaveCount(0)
  await button(page, 'Check steps').click()
  await expect(page.getByText('These steps check out.')).toBeVisible()
})
test('no stale feedback, save retry and malformed response rejected', async ({
  page,
}) => {
  await button(page, 'Linear').click()
  await page.route('**/__fixtures/save', (route) => route.abort(), { times: 1 })
  await button(page, 'Save').click()
  await expect(page.getByRole('alert')).toBeVisible()
  const wait = page.waitForRequest('**/__fixtures/check/*')
  await button(page, 'Check steps').click()
  await wait
  await page.locator('.working input').last().fill('revised')
  await expect(button(page, 'Check steps')).toBeEnabled()
  await page.route('**/__fixtures/check/*', (route) =>
    route.fulfill({
      json: {
        status: 'incorrect',
        answerLocked: false,
        firstWrongLine: 8,
        hint: 'late',
        category: 'SIGN_ERROR',
      },
    }),
  )
  await button(page, 'Check steps').click()
  await expect(page.getByRole('alert')).toContainText('Unexpected')
  await expect(page.locator('.wrong')).toHaveCount(0)
  await expect(button(page, 'Answer locked')).toBeDisabled()
})
test('editing during in-flight save preserves version sync without conflict', async ({
  page,
}) => {
  await button(page, 'Linear').click()
  const saveReq = page.waitForRequest('**/__fixtures/save')
  const saveRes = page.waitForResponse('**/__fixtures/save')
  await button(page, 'Save').click()
  await saveReq
  await page.locator('.working input').last().fill('2x=8')
  await saveRes
  await expect(button(page, 'Save')).toBeEnabled()
  await button(page, 'Save').click()
  await expect(page.getByText('Saved', { exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})
test('phase 7 symbol toolbar insertion, student overview, and history filter', async ({
  page,
}) => {
  await expect(
    page.getByText(/Confirm your problem statement first/),
  ).toBeVisible()
  const line1 = page.getByLabel('Line 1', { exact: true })
  await line1.fill('x + 3 = 0')
  await line1.focus()
  await page.evaluate(() => {
    const input = document.querySelector<HTMLInputElement>('.working input')!
    input.setSelectionRange(1, 1)
  })
  await page.getByRole('button', { name: 'Insert ²' }).click()
  await expect(line1).toHaveValue('x² + 3 = 0')
  await capture(page, 'phase7-tutor-workspace')

  await page.getByLabel('Type or paste your problem').fill('x² + 3 = 0')
  await button(page, 'Confirm problem').click()
  await button(page, 'Save').click()
  await expect(page.getByText('Saved', { exact: true })).toBeVisible()

  await page.getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByText('Continue learning')).toBeVisible()
  await expect(page.locator('main').getByText('x² + 3 = 0')).toBeVisible()
  await capture(page, 'phase7-student-overview')

  await page.getByRole('link', { name: 'History', exact: true }).click()
  await page.getByLabel('Filter saved work').fill('x² + 3 = 0')
  await expect(page.locator('.list-item')).toHaveCount(1)
  await capture(page, 'phase7-history')
})
