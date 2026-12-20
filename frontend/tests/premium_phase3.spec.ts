import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { signIn } from './helpers'

async function waitForTheme(page: Page, theme: 'light' | 'dark') {
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
  await page.evaluate(async () => {
    await Promise.all(
      document
        .getAnimations()
        .map((anim) => anim.finished.catch(() => undefined)),
    )
  })
}

async function assertAccessible(page: Page, label: string) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(
    results.violations,
    `Accessibility violations (${label}): ${JSON.stringify(results.violations, null, 2)}`,
  ).toEqual([])
}

test('premium suite tabs, arcvoice fallback, pwa manifest, mobile overflow, and wcag aa', async ({
  page,
}) => {
  await signIn(page, 'student', '/premium')
  await expect(
    page.getByRole('heading', { name: 'Notes, Formulas & Focus' }),
  ).toBeVisible()

  await page.setViewportSize({ width: 1280, height: 720 })
  await waitForTheme(page, 'light')
  await assertAccessible(page, 'student-premium-light')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await waitForTheme(page, 'dark')
  await assertAccessible(page, 'student-premium-dark')

  // Formula Vault
  await page.getByRole('tab', { name: 'Formula Vault' }).click()
  await expect(page.getByText('Quadratic Formula')).toBeVisible()
  await assertAccessible(page, 'student-formulas-dark')

  // Focus Studio
  await page.getByRole('tab', { name: 'Focus Studio' }).click()
  await expect(
    page.getByRole('heading', { name: 'Focus Studio' }),
  ).toBeVisible()

  // Achievements
  await page.getByRole('tab', { name: 'Achievements' }).click()
  await expect(page.getByText('First Step')).toBeVisible()

  // ArcVoice
  await page.getByRole('tab', { name: 'ArcVoice' }).click()
  await expect(
    page.getByRole('heading', { name: 'ArcVoice — Voice Tutor' }),
  ).toBeVisible()

  // ArcCommand keyboard shortcut & role safety
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('dialog')).toBeVisible()
  await expect(page.getByText('Open Learning DNA')).toBeVisible()
  await expect(page.getByText('Manage Classes')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toBeHidden()

  // Mobile 390x844 zero horizontal overflow
  await page.setViewportSize({ width: 390, height: 844 })
  for (const tabName of [
    'ArcNotes',
    'Formula Vault',
    'Focus Studio',
    'Achievements',
    'ArcVoice',
  ]) {
    await page.getByRole('tab', { name: tabName }).click()
    const overflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth,
    )
    expect(
      overflow,
      `Horizontal overflow on Premium tab "${tabName}" at 390x844`,
    ).toBe(false)
  }

  // PWA manifest check
  const manifestRes = await page.request.get('/manifest.webmanifest')
  expect(manifestRes.ok()).toBe(true)
  const manifest = await manifestRes.json()
  expect(manifest.display).toBe('standalone')
  expect(manifest.short_name).toBe('AxiomArc')
})

test('teacher role-specific arccommand and sidebar isolation', async ({
  page,
}) => {
  await signIn(page, 'teacher', '/premium')
  await page.getByLabel(/Language|भाषा/).selectOption('en')
  const navText = await page.locator('nav').first().innerText()
  expect(navText).not.toContain('Practice')

  await page.getByRole('button', { name: 'Open ArcCommand (Ctrl+K)' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await expect(page.getByText('Open Personal AI Tutor')).toBeVisible()
  await expect(page.getByText('Manage Classes')).toBeVisible()
})
