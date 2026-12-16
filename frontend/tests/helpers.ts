import { expect, type Page } from '@playwright/test'
export async function signIn(
  page: Page,
  role = 'student',
  target = '/sign-in',
) {
  await page.goto(target)
  await page.getByLabel('Email').fill(role + '@example.test')
  await page.getByLabel('Password', { exact: true }).fill('learn-demo')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.locator('.workspace')).toBeVisible()
  const next = page.getByRole('button', { name: 'Continue' })
  if (await next.count()) await next.click()
  await expect(page.locator('.workspace nav')).toBeVisible()
}
export function capture(page: Page, name: string) {
  return page.screenshot({
    path: 'output/playwright/' + name + '.png',
    fullPage: true,
  })
}
