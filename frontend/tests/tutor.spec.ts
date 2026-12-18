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
  await capture(page, 'phase10-empty-desktop')
  await expect(page.getByText('What are we learning today?')).toBeVisible()

  await page.getByRole('button', { name: /Write working steps first/ }).click()
  const line = page.getByLabel('Line 1', { exact: true })
  await line.fill('Keep me')

  const plus = page.getByRole('button', { name: 'Attach image or steps' })
  await plus.click()
  const menu = page.getByRole('menu', { name: 'Attachment options' })
  await expect(menu.getByText('Upload Image')).toBeVisible()
  await expect(menu.getByText('Take Photo')).toBeHidden()
  await page.keyboard.press('Escape')
  await expect(menu).toBeHidden()

  await page.setViewportSize({ width: 390, height: 844 })
  await capture(page, 'phase10-empty-mobile')
  await plus.click()
  await expect(menu.getByText('Take Photo')).toBeVisible()
  await capture(page, 'phase10-attach-menu-mobile')

  const camera = menu.locator('input[capture]')
  const changes: string[] = []
  page.on('request', (req) => {
    if (/(__fixtures\/(save|check|submit))/.test(req.url()))
      changes.push(req.url())
  })

  await camera.dispatchEvent('cancel')
  await camera.setInputFiles({ ...image, buffer: Buffer.from('invalid') })
  await expect(page.getByRole('alert')).toContainText('valid JPEG')
  await plus.click()
  await menu
    .locator('input[capture]')
    .setInputFiles({ ...image, name: 'blur.png' })
  await button(page, 'Extract text').click()
  await expect(page.getByRole('alert')).toContainText('clearer')
  await page.keyboard.press('Escape')
  await expect(line).toHaveValue('Keep me')

  await plus.click()
  await menu.locator('input[capture]').setInputFiles(image)
  await button(page, 'Extract text').click()
  await expect(page.locator('mark')).toHaveText('1l')
  await expect(button(page, 'Check steps')).toHaveCount(0)
  await page.getByLabel('Extracted problem').fill('2x+3=11')
  await button(page, 'Confirm text').click()
  await expect(page.locator('.question p')).toHaveText('2x+3=11')
  await expect(button(page, 'Check steps')).toBeEnabled()
  await expect(line).toHaveValue('Keep me')
  expect(changes).toEqual([])

  // Opening and removing an attachment must not mutate confirmed problem or lines
  await plus.click()
  await menu.locator('input[capture]').setInputFiles(image)
  await button(page, 'Remove attachment').click()
  await expect(page.getByRole('dialog')).toBeHidden()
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
  await expect(page.getByRole('alert')).toContainText(
    'The final answer is still locked',
  )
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

test('phase 7 and 10 composer step entry, symbol insertion, no top clipping, and history', async ({
  page,
}) => {
  await page.getByLabel('Type or paste your problem').fill('x² + 3 = 0')
  await button(page, 'Confirm problem').click()

  // Verify session header sits completely below the topbar with zero clipping
  const overlap = await page.evaluate(() => {
    const topbar = document
      .querySelector('.app-topbar')
      ?.getBoundingClientRect()
    const heading = document
      .querySelector('.tutor-session-title')
      ?.getBoundingClientRect()
    if (!topbar || !heading) return true
    return heading.top < topbar.bottom - 1
  })
  expect(overlap).toBe(false)

  await expect(
    page.getByText(/Enter at least one non-empty step/),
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

  // Test persistent composer adding a next working step via Enter without firing a check/save
  const silentChecks: string[] = []
  page.on('request', (req) => {
    if (/(__fixtures\/(check|save|submit))/.test(req.url()))
      silentChecks.push(req.url())
  })
  const stepBox = page.getByLabel('Add next working step')
  await stepBox.fill('x² = -3')
  await expect(stepBox).toHaveValue('x² = -3')
  await stepBox.press('Enter')
  await expect(page.getByLabel('Line 2', { exact: true })).toHaveValue(
    'x² = -3',
  )
  expect(silentChecks).toEqual([])
  await capture(page, 'phase10-conversation-desktop')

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
