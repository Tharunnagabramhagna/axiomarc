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

test('student education hub tabs, readiness cold-start, mobile overflow, and wcag aa', async ({
  page,
}) => {
  await signIn(page, 'student', '/education')
  await expect(
    page.getByRole('heading', { name: 'Study Plans, Exams & Readiness' }),
  ).toBeVisible()
  await expect(page.getByText('No study plan yet')).toBeVisible()

  await page.setViewportSize({ width: 1280, height: 720 })
  await waitForTheme(page, 'light')
  await assertAccessible(page, 'student-education-light')
  await page.getByRole('button', { name: 'Dark theme' }).click()
  await waitForTheme(page, 'dark')
  await assertAccessible(page, 'student-education-dark')

  await page.getByRole('tab', { name: 'Exam Studio' }).click()
  await expect(page.getByText('No mock exams yet')).toBeVisible()

  await page.getByRole('tab', { name: 'Exam Readiness' }).click()
  await expect(page.getByText(/Insufficient syllabus coverage/i)).toBeVisible()
  await assertAccessible(page, 'student-readiness-dark')

  await page.getByRole('tab', { name: 'AnswerSheet AI' }).click()
  await expect(page.getByText('No answer sheets uploaded yet')).toBeVisible()

  await page.getByRole('tab', { name: 'Adaptive Tasks' }).click()
  await expect(page.getByText('No adaptive assignments yet')).toBeVisible()

  await page.setViewportSize({ width: 390, height: 844 })
  for (const tabName of [
    'Study Navigator',
    'Exam Studio',
    'Exam Readiness',
    'AnswerSheet AI',
    'Adaptive Tasks',
  ]) {
    await page.getByRole('tab', { name: tabName }).click()
    const overflow = await page.evaluate(
      () =>
        document.documentElement.scrollWidth >
        document.documentElement.clientWidth,
    )
    expect(
      overflow,
      `Horizontal overflow on Student Education tab "${tabName}" at 390x844`,
    ).toBe(false)
  }
})

test('teacher education studio tabs, isolation, and wcag aa', async ({
  page,
}) => {
  await signIn(page, 'teacher', '/education')
  await page.getByLabel(/Language|भाषा/).selectOption('en')
  await expect(
    page.getByRole('heading', { name: 'Education & Examination Studio' }),
  ).toBeVisible()
  await expect(page.getByText('Question Vault is empty')).toBeVisible()

  const navText = await page.locator('nav').first().innerText()
  expect(navText).not.toContain('Practice')

  await page.getByRole('tab', { name: 'Teacher Copilot' }).click()
  await expect(
    page.getByRole('heading', { name: 'AI Teacher Copilot' }),
  ).toBeVisible()

  await page.getByRole('tab', { name: 'Exam Studio' }).click()
  await expect(
    page.getByRole('heading', { name: 'Exam Studio & Publishing' }),
  ).toBeVisible()

  await page.getByRole('tab', { name: 'Classroom Heatmap' }).click()
  await expect(
    page.getByRole('heading', { name: 'Classroom Intelligence' }),
  ).toBeVisible()

  await page.getByRole('tab', { name: 'Adaptive Assign' }).click()
  await expect(
    page.getByRole('heading', { name: 'Adaptive Assignments' }),
  ).toBeVisible()

  await page.setViewportSize({ width: 1280, height: 720 })
  await assertAccessible(page, 'teacher-education-light')
})
