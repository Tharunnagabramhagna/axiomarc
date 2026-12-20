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

test('learning dna hub tabs, cold-start honesty, mobile layout, and wcag aa', async ({
  page,
}) => {
  await signIn(page, 'student', '/learning-dna')
  await expect(
    page.getByRole('heading', { name: 'Learning DNA & Intelligence' }),
  ).toBeVisible()
  await expect(
    page.getByText(/Neutral starter plan until sufficient verified practice/i),
  ).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Reset profile' }),
  ).toBeVisible()

  // Light and dark WCAG AA scan on Overview
  await page.setViewportSize({ width: 1280, height: 720 })
  await waitForTheme(page, 'light')
  await assertAccessible(page, 'learning-dna-overview-light')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await waitForTheme(page, 'dark')
  await assertAccessible(page, 'learning-dna-overview-dark')

  // Mistake DNA tab (honest empty state)
  await page.getByRole('tab', { name: 'Mistake DNA' }).click()
  await expect(page.getByText('No verified mistake patterns yet')).toBeVisible()

  // Knowledge Atlas tab + concept selection (cold-start: Not assessed, no fake %)
  await page.getByRole('tab', { name: 'Knowledge Atlas' }).click()
  await expect(page.getByText('Not assessed').first()).toBeVisible()
  await page
    .getByRole('listitem')
    .filter({ hasText: 'One-variable linear equations' })
    .click()
  await expect(
    page.getByRole('complementary').getByText('One-variable linear equations'),
  ).toBeVisible()
  await assertAccessible(page, 'learning-dna-atlas-dark')

  // Graph Studio tab + preset + zoom/pan/reset
  await page.getByRole('tab', { name: 'Graph Studio' }).click()
  await expect(
    page.getByRole('heading', { name: 'Graph Studio' }),
  ).toBeVisible()
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await page.getByRole('button', { name: 'Pan right' }).click()
  await page.getByRole('button', { name: 'Reset view' }).click()
  await assertAccessible(page, 'learning-dna-graph-dark')

  // Math Motion tab + playback controls + static accessible table
  await page.getByRole('tab', { name: 'Math Motion' }).click()
  await expect(page.getByRole('button', { name: 'Next' })).toBeVisible()
  await expect(page.getByText('Step 1 / 3')).toBeVisible()
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page.getByText('Step 2 / 3')).toBeVisible()
  await expect(page.getByText('3x = 12').first()).toBeVisible()
  await page.getByRole('button', { name: 'Replay' }).click()
  await expect(page.getByText('Step 1 / 3')).toBeVisible()
  await assertAccessible(page, 'learning-dna-motion-dark')

  // Learning Replay tab (honest empty state in fixture mode)
  await page.getByRole('tab', { name: 'Learning Replay' }).click()
  await expect(page.getByText('No learning replays yet')).toBeVisible()

  // Mobile 390x844 horizontal overflow check across key tabs
  await page.setViewportSize({ width: 390, height: 844 })
  for (const tabName of [
    'Overview',
    'Knowledge Atlas',
    'Graph Studio',
    'Math Motion',
    'Learning Replay',
  ]) {
    await page.getByRole('tab', { name: tabName }).click()
    const overflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth,
    )
    expect(
      overflow,
      `Horizontal overflow on Learning DNA tab "${tabName}" at 390x844`,
    ).toBe(false)
  }
})

test('teaching modes in tutor and teacher personal learning dna isolation', async ({
  page,
}) => {
  await signIn(page, 'student', '/practice')
  const modeSelect = page.getByLabel('Teaching mode')
  await expect(modeSelect).toBeVisible()
  await modeSelect.selectOption('exam_prep')
  await expect(modeSelect).toHaveValue('exam_prep')

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/$/)

  await signIn(page, 'teacher', '/learning-dna')
  await page.getByLabel(/Language|भाषा/).selectOption('en')
  await expect(page.getByText('Teacher Personal Learning DNA')).toBeVisible()
  const navText = await page.locator('nav').first().innerText()
  expect(navText).not.toContain('Practice')
})
