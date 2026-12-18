import { test, expect } from '@playwright/test'
import { signIn, capture } from './helpers'
test('validation, demo credentials and first language choice', async ({
  page,
}) => {
  await page.goto('/sign-in')
  const submit = page.getByRole('button', { name: 'Sign in' })
  await submit.click()
  await expect(page.getByRole('alert')).toContainText('valid email')
  await page.getByLabel('Email').fill('student@example.test')
  const password = page.getByLabel('Password', { exact: true })
  await password.fill('incorrect')
  await page.getByRole('button', { name: 'Show password' }).click()
  await expect(password).toHaveAttribute('type', 'text')
  await submit.click()
  await expect(page.getByRole('alert')).toContainText('Incorrect')
  await password.fill('learn-demo')
  await submit.click()
  await expect(page.getByText('Choose your language')).toBeVisible()
  await page.getByLabel('हिन्दी', { exact: true }).check()
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
  await page.reload()
  await expect(page.getByText('अभ्यास', { exact: true })).toBeVisible()
  await page.locator('.avatar').click()
  await page.getByLabel('English', { exact: true }).check()
  await page.locator('main form button').click()
  await expect(page.getByRole('status')).toHaveText('Saved')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/$/)
  await page.goto('/teacher')
  await expect(page.getByLabel('Email')).toBeVisible()
})
test('teacher role protected, cookie expiry', async ({ page, context }) => {
  await signIn(page, 'teacher', '/practice')
  await expect(page).toHaveURL(/teacher$/)
  await expect(page.locator('nav')).not.toContainText('Practice')
  await page.locator('.avatar').click()
  await context.clearCookies()
  await page.getByRole('button', { name: 'Save preference' }).click()
  await expect(page.getByRole('alert')).toContainText('expired')
})
test('mobile landing and navigation', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Menu' }).click()
  await page.getByRole('navigation').getByText('For teachers').click()
  await expect(page.getByText('Set an assignment')).toBeVisible()
  await capture(page, 'public-mobile')
})
test('get started intro skip, role selection, honest signup, and server-authoritative role', async ({
  page,
}) => {
  await page.goto('/get-started')
  await expect(page.getByRole('main')).toBeVisible()
  const skip = page.getByRole('button', { name: 'Skip intro' })
  if (await skip.isVisible()) await skip.click()
  await expect(page.getByText('How will you use AxiomArc?')).toBeVisible()
  await page.getByRole('button', { name: 'Replay intro' }).click()
  await expect(skip).toBeVisible()
  await page.waitForTimeout(1600)
  await capture(page, 'phase11-getstarted-intro')
  await skip.click()
  await expect(page.getByText('How will you use AxiomArc?')).toBeVisible()
  // Returning user in the same session skips intro automatically
  await page.reload()
  await expect(page.getByText('How will you use AxiomArc?')).toBeVisible()
  await expect(skip).toHaveCount(0)
  await capture(page, 'phase6-role-selection')

  await page.getByRole('link', { name: 'Continue as Teacher' }).click()
  await expect(page).toHaveURL(/\/teacher\/sign-in$/)
  await expect(
    page.getByRole('heading', { name: 'Teacher sign in' }),
  ).toBeVisible()
  await capture(page, 'phase6-teacher-signin')

  await page.getByRole('tab', { name: 'Create account' }).click()
  await expect(page).toHaveURL(/\/teacher\/sign-up$/)
  await expect(
    page.getByRole('button', { name: 'Registration unavailable' }),
  ).toBeDisabled()
  await expect(
    page.getByText(/Account creation is not connected yet/),
  ).toBeVisible()
  await capture(page, 'phase6-teacher-signup')

  // Role selection is navigation intent only: student account on teacher sign-in routes to /student
  await page.getByRole('tab', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/teacher\/sign-in$/)
  await expect(
    page.getByRole('heading', { name: 'Teacher sign in' }),
  ).toBeVisible()
  await page.getByLabel('Email').fill('student@example.test')
  await page.getByLabel('Password', { exact: true }).fill('learn-demo')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.locator('.workspace')).toBeVisible()
  const cont = page.getByRole('button', { name: 'Continue' })
  if (await cont.count()) await cont.click()
  await expect(page).toHaveURL(/\/student$/)
})
