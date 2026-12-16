import { test, expect } from '../../frontend/node_modules/@playwright/test'

test('full-stack live browser E2E: teacher, student, SymPy step verification, reveal, history, and insights', async ({
  page,
  browser,
}) => {
  const unique = Date.now()
  const teacherEmail = `teacher.${unique}@school.edu`
  const studentEmail = `student.${unique}@school.edu`

  // 1. Teacher registers via live UI (/teacher/sign-up)
  await page.goto('/get-started')
  const skip = page.getByRole('button', { name: 'Skip intro' })
  if (await skip.isVisible()) await skip.click()
  await page.getByRole('link', { name: 'Continue as Teacher' }).click()
  await page.getByRole('tab', { name: 'Create account' }).click()
  await page.getByLabel('Full name').fill('Meera Rao')
  await page.getByLabel('Email').fill(teacherEmail)
  await page.getByLabel('Password', { exact: true }).fill('TeacherPass123!')
  await page.getByLabel('Confirm password').fill('TeacherPass123!')
  await page.getByRole('button', { name: 'Create account' }).click()

  // First-login language onboarding
  await expect(page.getByText('Choose your language')).toBeVisible()
  await page.getByLabel('English', { exact: true }).check()
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page).toHaveURL(/\/teacher$/)

  // 2. Teacher creates a class and publishes an assignment
  await page.getByRole('button', { name: 'Create class' }).first().click()
  const classDialog = page.getByRole('dialog')
  await classDialog.getByLabel('Class name').fill('Live Class 10A')
  await classDialog.getByRole('button', { name: 'Create class' }).click()
  await expect(classDialog).toBeHidden()

  await page.getByRole('link', { name: 'Manage classes' }).click()
  await expect(page).toHaveURL(/\/classes$/)
  const joinCode = await page.locator('main aside strong').innerText()
  expect(joinCode.length).toBeGreaterThanOrEqual(6)

  await page.getByRole('button', { name: 'New assignment' }).click()
  await page.getByLabel('Title').fill('Linear & Quadratic Practice')
  await page.getByLabel('Question 1').fill('2x+3=11')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expect(page.getByText(/Draft · Questions 1/)).toBeVisible()

  await page.getByRole('button', { name: 'Publish' }).click()
  await page.getByRole('button', { name: 'Confirm publication' }).click()
  await expect(page.getByText(/Published · Questions 1/)).toBeVisible()

  // 3. Student registers in a separate browser context
  const studentCtx = await browser.newContext({
    baseURL: 'http://127.0.0.1:8010',
  })
  const student = await studentCtx.newPage()
  await student.goto('/student/sign-up')
  await student.getByLabel('Full name').fill('Aarav Shah')
  await student.getByLabel('Email').fill(studentEmail)
  await student.getByLabel('Password', { exact: true }).fill('StudentPass123!')
  await student.getByLabel('Confirm password').fill('StudentPass123!')
  await student.getByRole('button', { name: 'Create account' }).click()

  // Choose Hindi first, verify reload persists Hindi, then switch to English
  await expect(student.getByText('Choose your language')).toBeVisible()
  await student.getByLabel('हिन्दी', { exact: true }).check()
  await student.getByRole('button', { name: 'Continue' }).click()
  await student.reload()
  await expect(student.locator('html')).toHaveAttribute('lang', 'hi')
  await student.locator('.avatar').click()
  await student.getByLabel('English', { exact: true }).check()
  await student.locator('main form button').click()
  await expect(student.getByRole('status')).toHaveText('Saved')

  // 4. Student joins the class using teacher's join code and opens Question 1
  await student
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Classes', exact: true })
    .click()
  await student.getByRole('button', { name: 'Join class' }).first().click()
  const joinDialog = student.getByRole('dialog')
  await joinDialog.getByLabel('Class code').fill(joinCode)
  await joinDialog.getByRole('button', { name: 'Join class' }).click()
  await expect(joinDialog).toBeHidden()
  await expect(student.getByText('Live Class 10A')).toBeVisible()

  await student.getByRole('button', { name: 'View questions' }).click()
  await student.getByText('Open question 1').click()
  await expect(student.locator('.question p')).toHaveText('2x+3=11')

  // 5. SymPy step verification -> SIGN_ERROR on line 2 + answer stays locked
  const line1 = student.getByLabel('Line 1', { exact: true })
  await line1.fill('2x+3=11')
  await line1.press('Enter')
  const line2 = student.getByLabel('Line 2', { exact: true })
  await line2.fill('2x=14')
  await student.getByRole('button', { name: 'Check steps' }).click()

  await expect(student.locator('.wrong')).toContainText('Revisit line 2')
  await expect(student.locator('.wrong')).toContainText(
    'What should you subtract from both sides?',
  )
  await expect(
    student.getByRole('button', { name: 'Answer locked', exact: true }),
  ).toBeDisabled()

  // Complete 2 more distinct attempts to reach 3 attempts / hint ladder completion
  await line2.fill('2x=9')
  await student.getByRole('button', { name: 'Check steps' }).click()
  await expect(student.locator('.wrong')).toBeVisible()

  await line2.fill('2x=10')
  await student.getByRole('button', { name: 'Check steps' }).click()
  await expect(
    student.getByRole('button', { name: 'Request answer', exact: true }),
  ).toBeEnabled()

  // Reveal answer from server, then correct line 2 and submit
  await student.getByRole('button', { name: 'Request answer', exact: true }).click()
  await expect(student.locator('strong.math')).toHaveText('x = 4')

  await line2.fill('2x=8')
  await student.getByRole('button', { name: 'Check steps' }).click()
  await expect(student.getByText('These steps check out.')).toBeVisible()

  await student.getByRole('button', { name: 'Submit work' }).click()
  await student.getByRole('button', { name: 'Confirm submission' }).click()
  await expect(student.getByText(/Turned in/)).toBeVisible()

  // 6. Private practice with Unicode math stays isolated from Assignments
  await student
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Practice', exact: true })
    .click()
  await student.getByLabel('Type or paste your problem').fill('x² − 5x + 6 = 0')
  await student.getByRole('button', { name: 'Confirm problem' }).click()
  const pLine1 = student.getByLabel('Line 1', { exact: true })
  await pLine1.fill('x² − 5x + 6 = 0')
  await pLine1.press('Enter')
  await student.getByLabel('Line 2', { exact: true }).fill('x(x − 2) − 3(x + 2) = 0')
  await student.getByRole('button', { name: 'Check steps' }).click()
  await expect(student.locator('.wrong')).toContainText('Revisit line 2')
  await expect(student.getByText('Saved', { exact: true })).toBeVisible()

  await student
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'History', exact: true })
    .click()
  await expect(student.locator('main').getByText('x² − 5x + 6 = 0')).toBeVisible()
  await expect(student.locator('main').getByText('2x+3=11')).toHaveCount(0)

  await student.getByRole('button', { name: 'Assignments' }).click()
  await expect(student.locator('main').getByText('2x+3=11')).toBeVisible()
  await expect(student.locator('main').getByText('x² − 5x + 6 = 0')).toHaveCount(0)
  await studentCtx.close()

  // 7. Teacher Insights shows Suppressed (< 3 students) and never leaks private practice
  await page
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Insights', exact: true })
    .click()
  await expect(page.locator('table')).toContainText('Suppressed')
  await expect(page.locator('table')).not.toContainText('Factoring')
})
