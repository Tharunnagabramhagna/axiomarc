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

async function assertAccessible(page: Page, contextLabel: string) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(
    results.violations,
    `Accessibility violations (${contextLabel}): ${JSON.stringify(results.violations, null, 2)}`,
  ).toEqual([])
}

test('liquid glass responsive viewports and wcag aa accessibility across tutor and settings', async ({
  page,
}) => {
  await signIn(page, 'student', '/practice')

  const viewports = [
    { width: 320, height: 568 },
    { width: 360, height: 800 },
    { width: 390, height: 844 },
    { width: 768, height: 1024 },
    { width: 1280, height: 720 },
    { width: 1440, height: 900 },
    { width: 1920, height: 1080 },
  ]

  for (const vp of viewports) {
    await page.setViewportSize(vp)
    const overflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth,
    )
    expect(
      overflow,
      `Horizontal overflow detected at ${vp.width}x${vp.height}`,
    ).toBe(false)
  }

  // Light and dark axe WCAG AA scan on /practice
  await page.setViewportSize({ width: 1280, height: 720 })
  await waitForTheme(page, 'light')
  await assertAccessible(page, 'student-practice-light')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await waitForTheme(page, 'dark')
  await assertAccessible(page, 'student-practice-dark')

  // Settings workspace renders cleanly and stays WCAG compliant
  await page.getByRole('link', { name: 'Settings' }).click()
  await expect(page).toHaveURL(/\/profile$/)
  await expect(
    page.getByRole('heading', { name: 'Profile & avatar' }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Email 2-step verification' }),
  ).toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Connected sign-in accounts' }),
  ).toBeVisible()
  await assertAccessible(page, 'student-settings-dark')
})

test('intent-aware conceptual tutor chat and teacher personal workspace access', async ({
  page,
}) => {
  await signIn(page, 'student', '/practice')

  // Conceptual starter answers in conversational thread cleanly
  await page.getByRole('button', { name: /Ask a math concept/i }).click()
  await expect(
    page.getByText(/positive counting number: 1, 2, 3/i),
  ).toBeVisible()
  await expect(page.getByText('math definition').first()).toBeVisible()

  // Switch cleanly back to Steps & Verify composer mode
  await page.getByRole('button', { name: 'Steps & Verify' }).click()
  await expect(page.getByLabel('Type or paste your problem')).toBeVisible()

  // Teacher gets personal AI Tutor & Analytics without touching classroom navigation
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/$/)

  await signIn(page, 'teacher', '/tutor')
  await page.getByLabel(/Language|भाषा/).selectOption('en')
  await expect(page).toHaveURL(/\/tutor$/)
  await expect(
    page.getByText(
      'Teacher private practice · Isolated from classroom insights',
    ),
  ).toBeVisible()
  await page.getByRole('link', { name: 'My Analytics' }).click()
  await expect(page).toHaveURL(/\/teacher\/analytics$/)
  await expect(
    page.getByRole('heading', { name: 'Personal practice & progress' }),
  ).toBeVisible()
  await expect(
    page.getByText('Scope: Personal Private Practice only.'),
  ).toBeVisible()
})
