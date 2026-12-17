import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { capture, signIn } from './helpers'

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

async function assertNoOverflow(page: Page, width: number) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  )
  expect(overflow, `Horizontal overflow detected at ${width}px`).toBe(false)
}

async function assertAccessible(page: Page, context: string) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const serious = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious',
  )
  expect(
    serious,
    `Accessibility violations on ${context}: ${JSON.stringify(serious, null, 2)}`,
  ).toEqual([])
}

test('accessibility scans across public and student routes in light and dark themes', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto('/')
  await assertAccessible(page, 'landing-light-en')
  await capture(page, 'landing-desktop-light')

  await page.getByLabel('Language').selectOption('hi')
  await assertAccessible(page, 'landing-light-hi')
  await capture(page, 'landing-desktop-hi')

  await page.getByRole('button', { name: 'गहरी थीम' }).click()
  await waitForTheme(page, 'dark')
  await assertAccessible(page, 'landing-dark-hi')
  await page.getByLabel('भाषा').selectOption('en')
  await capture(page, 'landing-desktop-dark')

  await page.goto('/sign-in')
  await assertAccessible(page, 'sign-in-dark')
  await page.getByRole('button', { name: 'Light theme' }).click()
  await waitForTheme(page, 'light')
  await assertAccessible(page, 'sign-in-light')
  await capture(page, 'sign-in-light')

  await page.goto('/get-started')
  const skip = page.getByRole('button', { name: 'Skip intro' })
  if (await skip.isVisible()) await skip.click()
  await assertAccessible(page, 'get-started-roles-light')
  await page.goto('/student/sign-in')
  await assertAccessible(page, 'student-signin-light')
  await capture(page, 'phase6-student-signin')
  await page.goto('/student/sign-up')
  await assertAccessible(page, 'student-signup-light')

  await signIn(page, 'student', '/practice')
  await page.getByRole('button', { name: 'Quadratic', exact: true }).click()
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toBeVisible()
  await assertAccessible(page, 'student-tutor-light')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await waitForTheme(page, 'dark')
  await assertAccessible(page, 'student-tutor-dark')
  await capture(page, 'tutor-quadratic-dark')

  await page.getByRole('link', { name: 'History' }).click()
  await assertAccessible(page, 'student-history-dark')

  await page.locator('.avatar').click()
  await assertAccessible(page, 'student-profile-dark')
})

test('accessibility scans across teacher studio routes in light and dark themes', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await signIn(page, 'teacher', '/teacher')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await waitForTheme(page, 'dark')
  await expect(page.getByText('Misconception snapshot')).toBeVisible()
  await assertAccessible(page, 'teacher-overview-dark')
  await page.getByRole('link', { name: 'Classes', exact: true }).click()
  await assertAccessible(page, 'teacher-classes-dark')
  await page
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Assignments', exact: true })
    .click()
  await assertAccessible(page, 'teacher-assignments-dark')
  await page.getByRole('link', { name: 'Insights', exact: true }).click()
  await expect(page.locator('table')).toBeVisible()
  await assertAccessible(page, 'teacher-insights-dark')
  await page.getByRole('button', { name: 'Light theme' }).click()
  await waitForTheme(page, 'light')
  await assertAccessible(page, 'teacher-insights-light')
})

test('responsive widths, skip link keyboard focus, and API failure honesty', async ({
  page,
}) => {
  const widths = [320, 390, 768, 1024, 1366, 1440]

  for (const width of widths) {
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/')
    await assertNoOverflow(page, width)
    if (width === 390) await capture(page, 'landing-390-light')
    if (width === 320) await capture(page, 'landing-320-light')
  }

  // Skip link should be visually clipped until focused, then jump to #main
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  const skip = page.locator('.skip')
  const unFocusedBox = await skip.boundingBox()
  expect(unFocusedBox?.width ?? 0).toBeLessThanOrEqual(2)
  await page.keyboard.press('Tab')
  await expect(skip).toBeFocused()
  const focusedBox = await skip.boundingBox()
  expect(focusedBox?.width ?? 0).toBeGreaterThan(40)
  await capture(page, 'landing-390-skip-focus')

  // Teacher & Student workspaces across mobile and desktop widths
  await signIn(page, 'student', '/practice')
  for (const width of [320, 390, 768, 1024, 1366]) {
    await page.setViewportSize({ width, height: 844 })
    await assertNoOverflow(page, width)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await capture(page, 'tutor-390-light')

  // Verify Hindi layout on mobile does not overflow
  await page.locator('.language select').selectOption('hi')
  await assertNoOverflow(page, 390)
  await capture(page, 'tutor-390-hi')
  await page.locator('.language select').selectOption('en')

  // API failure must surface explicit error without silent fixture fallback
  await page.getByRole('button', { name: 'Linear', exact: true }).click()
  await page.route(
    '**/__fixtures/check/*',
    (route) => route.fulfill({ status: 500 }),
    { times: 1 },
  )
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('request failed')
  await expect(page.locator('.wrong')).toHaveCount(0)
  await expect(
    page.getByRole('button', { name: 'Answer locked', exact: true }),
  ).toBeDisabled()
})

test('phase 5 collapsible sidebar persistence and mobile drawer navigation', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await signIn(page, 'student', '/practice')
  const shell = page.locator('.app-shell')
  await expect(shell).not.toHaveClass(/collapsed/)
  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await expect(shell).toHaveClass(/collapsed/)
  await page.reload()
  await expect(shell).toHaveClass(/collapsed/)
  await capture(page, 'phase5-sidebar-collapsed')
  await page.getByRole('button', { name: 'Expand sidebar' }).click()
  await expect(shell).not.toHaveClass(/collapsed/)
  await capture(page, 'phase5-sidebar-expanded')

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Open navigation' }).click()
  const drawer = page.getByRole('dialog', { name: 'Navigation' })
  await expect(drawer).toBeVisible()
  await capture(page, 'phase5-mobile-drawer')
  await page.keyboard.press('Escape')
  await expect(drawer).toBeHidden()
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await drawer.getByRole('link', { name: 'Classes' }).click()
  await expect(drawer).toBeHidden()
  await expect(page).toHaveURL(/\/classes$/)
  await assertNoOverflow(page, 390)
})

test('phase 9 reduced-motion intro skip and responsive width sweep', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/get-started')
  await expect(page.getByText('How will you use AxiomArc?')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Skip intro' })).toHaveCount(0)

  await page.emulateMedia({ reducedMotion: 'no-preference' })
  for (const width of [320, 390, 768, 1024, 1366, 1440]) {
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/student/sign-in')
    await assertNoOverflow(page, width)
  }

  await signIn(page, 'teacher', '/teacher')
  for (const width of [320, 390, 768, 1024, 1366, 1440]) {
    await page.setViewportSize({ width, height: 844 })
    await assertNoOverflow(page, width)
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await capture(page, 'phase9-teacher-390-dark')
  await page.locator('.language select').selectOption('hi')
  await assertNoOverflow(page, 390)
  await capture(page, 'phase9-teacher-390-hi-dark')
})

test('phase 12 persistent composer dock, long working scroll, and reduced motion', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 1366, height: 768 })
  await signIn(page, 'student', '/tutor')
  await expect(page.getByText('What are we learning today?')).toBeVisible()

  await page.getByRole('button', { name: 'Quadratic', exact: true }).click()
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toBeVisible()

  // Append extra steps via persistent composer so conversation thread scrolls independently
  const addStep = page.getByLabel('Add next working step')
  for (let s = 4; s <= 9; s++) {
    await addStep.fill(`(x - 2)(x - 3) = 0 # step ${s}`)
    await addStep.press('Enter')
  }
  await page
    .getByLabel('Add line', { exact: false })
    .first()
    .isVisible()
    .catch(() => {})
  const addLineBtn = page.getByRole('button', { name: 'Add line' })
  await addLineBtn.scrollIntoViewIfNeeded()
  await expect(addLineBtn).toBeVisible()

  // Scroll back to top of long thread -> Scroll-to-latest control appears & works
  await page.locator('.tutor-thread').evaluate((el) => {
    el.scrollTop = 0
    el.dispatchEvent(new Event('scroll'))
  })
  const latestBtn = page.getByRole('button', { name: 'Scroll to latest' })
  await expect(latestBtn).toBeVisible()
  await latestBtn.click()
  await expect(latestBtn).toBeHidden()

  const dockBox = await page.locator('.tutor-composer-dock').boundingBox()
  const threadBox = await page.locator('.tutor-thread').boundingBox()
  expect(
    dockBox && threadBox && threadBox.y + threadBox.height <= dockBox.y + 1,
  ).toBe(true)
  await capture(page, 'phase12-composer-desktop')

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await assertNoOverflow(page, 390)
  await capture(page, 'phase12-composer-mobile-dark')
})
