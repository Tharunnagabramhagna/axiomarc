import { test, expect, type Page } from '@playwright/test'
import { capture, signIn } from './helpers'

const button = (page: Page, name: string) =>
  page.getByRole('button', { name, exact: true })
async function classAction(page: Page, label: string, value: string) {
  await button(page, label).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('textbox').fill(value)
  await dialog.getByRole('button', { name: label }).click()
  await expect(dialog).toBeHidden()
}
test('teacher to student assignment lifecycle and history boundaries', async ({
  page,
  browser,
}) => {
  test.setTimeout(60000)
  await signIn(page, 'teacher', '/classes')
  await classAction(page, 'Create class', 'Year 10 B')
  await expect(button(page, 'Year 10 B')).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  const code = await page.locator('main aside strong').innerText()
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await button(page, 'Copy code').click()
  await expect(page.getByText('Copied')).toBeVisible()
  await button(page, 'New assignment').click()
  await page.getByLabel('Title').fill('Sign practice')
  await page.getByLabel('Question 1').fill('2x+3=11')
  await button(page, 'Preview').click()
  await expect(page.locator('dialog li')).toHaveText('2x+3=11')
  await button(page, 'Save draft').click()
  await button(page, 'Edit draft').click()
  await button(page, 'Add question').click()
  await page.getByLabel('Question 2', { exact: true }).fill('x² − 5x + 6 = 0')
  const draftResponse = page.waitForResponse('**/__fixtures/draft')
  await button(page, 'Save draft').click()
  const savedDraft = (await (await draftResponse).json()) as { id: string }
  await expect(page.getByText(/Draft · Questions 2/)).toBeVisible()
  const student = await browser.newPage({
    baseURL: 'http://127.0.0.1:5184',
    viewport: { width: 390, height: 844 },
  })
  await signIn(student, 'student', '/classes')
  await button(student, 'Join class').click()
  const joinDialog = student.getByRole('dialog')
  await joinDialog.getByRole('textbox').fill('INVALID9')
  await joinDialog.getByRole('button', { name: 'Join class' }).click()
  await expect(joinDialog.getByRole('alert')).toContainText(
    'Class code not found',
  )
  await joinDialog.getByRole('button', { name: 'Close' }).click()
  await expect(joinDialog).toBeHidden()
  await classAction(student, 'Join class', code)
  await expect(student.getByText('Year 10 B')).toBeVisible()
  await expect(student.getByText('Sign practice')).toHaveCount(0)
  await student.goto(
    '/practice?task=' + encodeURIComponent(savedDraft.id + ':0'),
  )
  await expect(student.getByRole('alert')).toContainText('Access denied')
  await student.goto('/classes')
  await button(page, 'Publish').click()
  await button(page, 'Confirm publication').click()
  await expect(page.getByText(/Published · Questions 2/)).toBeVisible()
  await expect(button(page, 'Publish')).toHaveCount(0)
  await expect(button(page, 'Edit draft')).toHaveCount(0)
  await student.reload()
  await button(student, 'View questions').click()
  await student.getByText('Open question 1').click()
  await expect(student.locator('.question p')).toHaveText('2x+3=11')
  await student.getByLabel('Line 1', { exact: true }).fill('2x+3=11')
  await button(student, 'Save').click()
  await expect(student.getByText('Saved', { exact: true })).toBeVisible()
  await button(student, 'Submit work').click()
  await button(student, 'Confirm submission').click()
  await expect(student.getByText('Submitted')).toBeVisible()
  await expect(button(student, 'Submit work')).toHaveCount(0)
  await student.getByRole('button', { name: 'Open navigation' }).click()
  await student
    .getByRole('dialog', { name: 'Navigation' })
    .getByText('Practice', { exact: true })
    .click()
  await student.getByLabel('Type or paste your problem').fill('5x = 20')
  await button(student, 'Confirm problem').click()
  await student.getByLabel('Line 1', { exact: true }).fill('x = 4')
  await button(student, 'Save').click()
  await expect(student.getByText('Saved', { exact: true })).toBeVisible()
  await student.getByRole('button', { name: 'Open navigation' }).click()
  await student
    .getByRole('dialog', { name: 'Navigation' })
    .getByText('History', { exact: true })
    .click()
  await expect(student.locator('main').getByText('5x = 20')).toBeVisible()
  await expect(student.locator('main').getByText('Submitted')).toHaveCount(0)
  await button(student, 'Assignments').click()
  await expect(
    student.locator('main').getByText('Submitted', { exact: true }),
  ).toBeVisible()
  await expect(student.locator('main').getByText('5x = 20')).toHaveCount(0)
  await student.locator('main').getByText('Submitted', { exact: true }).click()
  await expect(student.locator('.working input')).not.toBeEditable()
  await capture(student, 'mobile-submitted')
  await student.close()
  await page.locator('nav').getByText('Insights').click()
  await button(page, 'Year 10 B').click()
  await expect(page.getByText(/No class insights/)).toBeVisible()

  await page.locator('nav').getByText('Classes').click()
  await button(page, 'Create class').click()
  const capDialog = page.getByRole('dialog')
  await capDialog.getByRole('textbox').fill('Year 10 Honors')
  await capDialog.getByRole('radio', { name: '300' }).click()
  await expect(capDialog.getByRole('radio', { name: '300' })).toHaveAttribute(
    'aria-checked',
    'true',
  )
  await capDialog.getByRole('button', { name: 'Create class' }).click()
  await expect(capDialog).toBeHidden()
  await expect(page.getByText(/0 \/ 300/)).toBeVisible()
  await page.getByLabel('Update capacity').selectOption('500')
  await button(page, 'Save capacity').click()
  await expect(page.getByText(/0 \/ 500/)).toBeVisible()
  await button(page, 'Pause enrollment').click()
  await expect(button(page, 'Reopen enrollment')).toBeVisible()
  await button(page, 'Regenerate code').click()
  await button(page, 'Confirm regeneration').click()
  await page.getByRole('button', { name: /Student roster/ }).click()
  await page.getByLabel('Search students by name or email').fill('nonexistent')
  await expect(page.getByText(/No matching students found/)).toBeVisible()
  await button(page, 'Clear').click()
  await expect(page.getByText(/No students enrolled yet/)).toBeVisible()
  await page.getByRole('button', { name: 'Close' }).click()
})
test('teacher insights respect suppression and class filters', async ({
  page,
}) => {
  await signIn(page, 'teacher', '/insights')
  await expect(page.locator('table')).toContainText('Suppressed')
  await expect(page.locator('table')).toContainText('12')
  await page.getByLabel('Assignment', { exact: true }).selectOption('algebra')
  await expect(page.locator('table')).toBeVisible()
  await capture(page, 'insights')

  await page.locator('nav').getByText('Classes').click()
  await classAction(page, 'Create class', 'No results')
  await page.locator('nav').getByText('Insights').click()
  await button(page, 'No results').click()
  await expect(page.getByText(/No class insights/)).toBeVisible()
  await expect(page.locator('table')).toHaveCount(0)

  await page.locator('nav').getByText('Overview').click()
  await expect(page.getByText('Misconception snapshot')).toBeVisible()
  await capture(page, 'phase8-teacher-overview')

  await button(page, 'New assignment').click()
  await page.getByLabel('Choose file').setInputFiles({
    name: 'sheet.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4'),
  })
  await expect(
    page.getByText(/PDF and DOCX import is not connected yet/),
  ).toBeVisible()
  await capture(page, 'phase8-assignment-draft')
})
