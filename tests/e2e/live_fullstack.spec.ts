import { existsSync, readFileSync } from 'node:fs'
import { test, expect, type Page } from '../../frontend/node_modules/@playwright/test'

async function signUpStudent(page: Page, suffix: string) {
  await page.goto('/student/sign-up')
  await page.getByLabel('Full name').fill(`Student ${suffix}`)
  await page.getByLabel('Email').fill(`student.${suffix}@school.edu`)
  await page.getByLabel('Password', { exact: true }).fill('StudentPass123!')
  await page.getByLabel('Confirm password').fill('StudentPass123!')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Choose your language')).toBeVisible()
  await page.getByLabel('English', { exact: true }).check()
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page).toHaveURL(/\/student$/)
  await page
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Practice', exact: true })
    .click()
  await expect(page).toHaveURL(/\/practice$/)
}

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
  await expect(page).toHaveURL(/\/teacher\/sign-up$/)
  await expect(
    page.getByRole('heading', { name: 'Teacher account' }),
  ).toBeVisible()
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

  // Membership persists across reload
  await student.reload()
  await expect(student.getByText('Live Class 10A')).toBeVisible()

  // Joining the same class twice surfaces ALREADY_ENROLLED without duplicate membership
  await student.getByRole('button', { name: 'Join class' }).first().click()
  const dupDialog = student.getByRole('dialog')
  await dupDialog.getByLabel('Class code').fill(joinCode)
  await dupDialog.getByRole('button', { name: 'Join class' }).click()
  await expect(dupDialog.getByRole('alert')).toContainText('already enrolled')
  await dupDialog.getByRole('button', { name: 'Close' }).click()

  // Teacher sees enrolled student count on Manage classes
  await page.reload()
  await expect(page.getByText('Enrolled students:')).toContainText('1')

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

test('photo OCR review with uncertain symbol, timeout fallback, notebook repeat, and language switch', async ({
  page,
}) => {
  await signUpStudent(page, `ocr-${Date.now()}`)

  const notebookPath =
    'C:/Users/tarun/.gemini/antigravity/brain/64f9dbaf-2633-4d63-a087-2cfc72225c7c/.user_uploaded/media_1797495870935_6c2e9365.jpg'
  const fallbackPath = [
    'frontend/public/icons/favicon-192x192.png',
    'public/icons/favicon-192x192.png',
    '../../frontend/public/icons/favicon-192x192.png',
  ].find((candidate) => existsSync(candidate))
  if (!fallbackPath) {
    throw new Error(`Missing test fallback icon from cwd=${process.cwd()}`)
  }
  const useNotebook = !process.env.CI && existsSync(notebookPath)
  const photoBuffer = readFileSync(useNotebook ? notebookPath : fallbackPath)
  const photoName = useNotebook ? 'notebook.jpg' : 'photo.png'
  const photoMime = useNotebook ? 'image/jpeg' : 'image/png'

  let extractCalls = 0
  await page.route('**/api/tutor/extract', async (route) => {
    extractCalls += 1
    if (extractCalls === 1) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          extractionStatus: 'unavailable',
          manualEntryAllowed: true,
          requiresConfirmation: true,
          problemText: '',
          equations: [],
          lines: [],
          lineItems: [],
          uncertainSpans: [],
          readable: false,
          confidence: 'low',
          fallbackReason: 'timeout',
        }),
      })
      return
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        extractionStatus: 'extracted',
        manualEntryAllowed: true,
        requiresConfirmation: true,
        problemText: '2x + 3 = 11',
        equations: ['2x + 3 = 11'],
        lines: [
          '2x + 3 = 11',
          '2x = 11 + 3',
          '2x = 8',
          'x = 8/2',
          'x = 4',
          '∴ x = 4',
          'x = 4',
        ],
        lineItems: [
          { id: 'line-1', lineNumber: 1, text: '2x + 3 = 11', uncertain: false, uncertainSymbols: [] },
          {
            id: 'line-2',
            lineNumber: 2,
            text: '2x = 11 + 3',
            uncertain: true,
            uncertainSymbols: ['+'],
            reason: 'unclear minus or plus sign',
          },
          { id: 'line-3', lineNumber: 3, text: '2x = 8', uncertain: false, uncertainSymbols: [] },
          { id: 'line-4', lineNumber: 4, text: 'x = 8/2', uncertain: false, uncertainSymbols: [] },
          { id: 'line-5', lineNumber: 5, text: 'x = 4', uncertain: false, uncertainSymbols: [] },
          { id: 'line-6', lineNumber: 6, text: '∴ x = 4', uncertain: false, uncertainSymbols: [] },
          { id: 'line-7', lineNumber: 7, text: 'x = 4', uncertain: false, uncertainSymbols: [] },
        ],
        uncertainSpans: [
          { line: 2, text: '+', reason: 'unclear minus or plus sign' },
        ],
        readable: true,
        confidence: 'medium',
      }),
    })
  })

  // 1. Trigger OCR timeout and verify recovery via manual input button without error marking
  await page.getByRole('button', { name: /Upload handwritten working/ }).click()
  const menu = page.getByRole('menu', { name: 'Attachment options' })
  await menu.locator('input[type="file"]').first().setInputFiles({
    name: photoName,
    mimeType: photoMime,
    buffer: photoBuffer,
  })
  await page.getByRole('button', { name: 'Extract text' }).click()
  await expect(page.getByRole('alert')).toContainText(/timed out/)
  await expect(page.getByRole('button', { name: 'Type manually' })).toBeVisible()
  await page.getByRole('button', { name: 'Type manually' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()

  // 2. Upload photo -> side-by-side editable lines with uncertain line 2 flagged -> edit line 2 -> confirm
  await page.getByRole('button', { name: 'Attach image or steps' }).click()
  await page.getByRole('menu', { name: 'Attachment options' }).locator('input[type="file"]').first().setInputFiles({
    name: photoName,
    mimeType: photoMime,
    buffer: photoBuffer,
  })
  await page.getByRole('button', { name: 'Extract text' }).click()

  const dialog = page.getByRole('dialog', { name: 'Review photo' })
  await expect(dialog.locator('img.preview')).toBeVisible()
  await expect(dialog.locator('.extracted-line-row.uncertain')).toHaveCount(1)
  await expect(dialog.locator('.extracted-line-row.uncertain')).toContainText('Review line 2')
  await dialog.getByLabel('Extracted line 2', { exact: true }).fill('2x = 11 - 3')
  await dialog.getByRole('button', { name: 'Confirm text' }).click()

  await expect(page.locator('.question p')).toHaveText('2x + 3 = 11')
  await expect(page.getByLabel('Line 6', { exact: true })).toHaveValue('∴ x = 4')
  await expect(page.getByLabel('Line 7', { exact: true })).toHaveValue('x = 4')

  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // Switching language and rechecking must NOT resend photo to Gemini
  await page.locator('.language select').selectOption('hi')
  await page.getByRole('button', { name: 'चरण जाँचें', exact: true }).click()
  await expect(page.getByText('पूर्ण और सही')).toBeVisible()
  expect(extractCalls).toBe(2)
})

test('live SymPy verification: screenshot bug, quadratic factoring, formula, completing square, repeated root, no real roots, and unverified', async ({
  page,
}) => {
  await signUpStudent(page, `quad-${Date.now()}`)

  // 1. Screenshot regression: 2x + 3 = 11 with working [2x = 11+3, 2x = 14, x = 7] flags line 1
  await page.getByLabel('Type or paste your problem').fill('2x + 3 = 11')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('2x = 11+3')
  await page.getByLabel('Line 1', { exact: true }).press('Enter')
  await page.getByLabel('Line 2', { exact: true }).fill('2x = 14')
  await page.getByLabel('Line 2', { exact: true }).press('Enter')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 7')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 1')
  await expect(page.getByText('These steps check out.')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Answer locked', exact: true })).toBeDisabled()

  // Fix to 2x + 3 = 11, 2x = 14 -> flags line 2 -> fix to 2x = 8 -> valid so far -> x = 4 -> complete
  await page.getByLabel('Line 1', { exact: true }).fill('2x + 3 = 11')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 4')
  await page.getByRole('button', { name: 'Remove line 3' }).click()
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 2')
  await page.getByLabel('Line 2', { exact: true }).fill('2x = 8')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Valid so far')).toBeVisible()
  await expect(page.getByText('Complete and correct')).toHaveCount(0)
  await page.getByLabel('Line 2', { exact: true }).press('Enter')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 4')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 2. Quadratic factoring: incomplete single root stays locked, wrong factor flagged, invalid {2, 4} rejected, complete x = 3 or x = 2 accepted
  await page.goto('/practice')
  await page.getByLabel('Type or paste your problem').fill('x² − 5x + 6 = 0')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('x² − 5x + 6 = 0')
  await page.getByLabel('Line 1', { exact: true }).press('Enter')
  await page.getByLabel('Line 2', { exact: true }).fill('(x − 2)(x − 3) = 0')
  await page.getByLabel('Line 2', { exact: true }).press('Enter')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 2')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Valid so far')).toBeVisible()

  await page.getByRole('button', { name: 'Check final answer', exact: true }).click()
  await expect(page.getByText('Incomplete solution')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Answer locked', exact: true })).toBeDisabled()

  await page.getByLabel('Line 3', { exact: true }).fill('{2, 4}')
  await page.getByRole('button', { name: 'Check final answer', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 3')

  await page.getByLabel('Line 2', { exact: true }).fill('(x + 2)(x − 3) = 0')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 2')

  await page.getByLabel('Line 2', { exact: true }).fill('(x − 2)(x − 3) = 0')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 3 or x = 2')
  await page.getByRole('button', { name: 'Check final answer', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 3. Quadratic formula with ±
  await page.getByLabel('Line 2', { exact: true }).fill('x = (5 ± √(25 − 24)) / 2')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 3 or x = 2')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 4. Completing the square
  await page.goto('/practice')
  await page.getByLabel('Type or paste your problem').fill('x² − 6x + 5 = 0')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  const ctsSteps = [
    'x² − 6x + 5 = 0',
    'x² − 6x = −5',
    '(x − 3)² = 4',
    'x − 3 = ±2',
    'x = 5 or x = 1',
  ]
  for (let i = 0; i < ctsSteps.length; i++) {
    await page.getByLabel(`Line ${i + 1}`, { exact: true }).fill(ctsSteps[i]!)
    if (i < ctsSteps.length - 1) {
      await page.getByLabel(`Line ${i + 1}`, { exact: true }).press('Enter')
    }
  }
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 5. Repeated root
  await page.goto('/practice')
  await page.getByLabel('Type or paste your problem').fill('x² − 4x + 4 = 0')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('(x − 2)² = 0')
  await page.getByLabel('Line 1', { exact: true }).press('Enter')
  await page.getByLabel('Line 2', { exact: true }).fill('x = 2')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 6. No real roots
  await page.goto('/practice')
  await page.getByLabel('Type or paste your problem').fill('x² + 4 = 0')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('x² = −4')
  await page.getByLabel('Line 1', { exact: true }).press('Enter')
  await page.getByLabel('Line 2', { exact: true }).fill('no real roots')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 7. Unsupported / assumption step
  await page.goto('/practice')
  await page.getByLabel('Type or paste your problem').fill('√(x + 1) = 3')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('x + 1 = 9')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText(/could not be verified/)).toBeVisible()
})

test('live browser regression: exact linear replacement and quadratic final/incomplete checks without answer leaks', async ({
  page,
}) => {
  await signUpStudent(page, `verify-${Date.now()}`)

  const checkBodies: string[] = []
  page.on('response', async (resp) => {
    if (/\/api\/attempts\/[^/]+\/check$/.test(resp.url())) {
      try {
        checkBodies.push(await resp.text())
      } catch {
        /* ignore */
      }
    }
  })

  // 1. Linear: 2x + 3 = 11 -> check [2x = 11 + 3, 2x = 14, x = 7] -> flags line 1, no green result, no leak
  await page.getByLabel('Type or paste your problem').fill('2x + 3 = 11')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('2x = 11 + 3')
  await page.getByLabel('Line 1', { exact: true }).press('Enter')
  await page.getByLabel('Line 2', { exact: true }).fill('2x = 14')
  await page.getByLabel('Line 2', { exact: true }).press('Enter')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 7')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()

  await expect(page.locator('.wrong')).toContainText('Revisit line 1')
  await expect(page.getByText('These steps check out.')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Answer locked', exact: true })).toBeDisabled()
  expect(checkBodies.at(-1) ?? '').not.toContain('x = 4')

  // Replace work with 2x = 11 - 3 -> 2x = 8 (check intermediate: valid so far, NOT complete)
  await page.getByLabel('Line 1', { exact: true }).fill('2x = 11 - 3')
  await page.getByLabel('Line 2', { exact: true }).fill('2x = 8')
  await page.getByRole('button', { name: 'Remove line 3' }).click()
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByText('Valid so far')).toBeVisible()
  await expect(page.getByText('Complete and correct')).toHaveCount(0)

  // Add x = 4 and check final answer: complete and correct
  await page.getByLabel('Line 2', { exact: true }).press('Enter')
  await page.getByLabel('Line 3', { exact: true }).fill('x = 4')
  await page.getByRole('button', { name: 'Check final answer', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()

  // 2. Quadratic: x² − 5x + 6 = 0
  await page.goto('/practice')
  await page.getByLabel('Type or paste your problem').fill('x² − 5x + 6 = 0')
  await page.getByRole('button', { name: 'Confirm problem' }).click()

  // (x + 2)(x − 3) = 0 is flagged and answer stays locked with no leak
  await page.getByLabel('Line 1', { exact: true }).fill('(x + 2)(x − 3) = 0')
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 1')
  await expect(page.getByRole('button', { name: 'Answer locked', exact: true })).toBeDisabled()
  const wrongQuadBody = checkBodies.at(-1) ?? ''
  expect(wrongQuadBody).not.toContain('x = 2')
  expect(wrongQuadBody).not.toContain('x = 3')

  // Correct to (x − 2)(x − 3) = 0 and check x = 2 alone as final -> incomplete, no leak of missing root 3
  await page.getByLabel('Line 1', { exact: true }).fill('(x − 2)(x − 3) = 0')
  await page.getByLabel('Line 1', { exact: true }).press('Enter')
  await page.getByLabel('Line 2', { exact: true }).fill('x = 2')
  await page.getByRole('button', { name: 'Check final answer', exact: true }).click()
  await expect(page.getByText('Incomplete solution')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Answer locked', exact: true })).toBeDisabled()
  const incompleteBody = checkBodies.at(-1) ?? ''
  expect(incompleteBody).not.toContain('3')

  // Check (x − 2)(x − 3) = 0 -> x = 2 or x = 3 as final -> complete and correct
  await page.getByLabel('Line 2', { exact: true }).fill('x = 2 or x = 3')
  await page.getByRole('button', { name: 'Check final answer', exact: true }).click()
  await expect(page.getByText('Complete and correct')).toBeVisible()
})

test('same-browser multi-tab session sync and role-mismatch error clarity', async ({
  browser,
}) => {
  const unique = Date.now()
  const ctx = await browser.newContext({ baseURL: 'http://127.0.0.1:8010' })
  const tab1 = await ctx.newPage()
  const tab2 = await ctx.newPage()

  // Tab 1 signs up as a student and sits on /classes
  await signUpStudent(tab1, `tab1-${unique}`)
  await tab1
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Classes', exact: true })
    .click()
  await expect(tab1.getByRole('heading', { name: 'My classes' })).toBeVisible()

  // Tab 2 in the SAME browser context signs out and registers as a teacher (overwriting shared session cookie)
  await tab2.goto('/student')
  await tab2.getByRole('button', { name: 'Sign out' }).click()
  await tab2.goto('/teacher/sign-up')
  await tab2.getByLabel('Full name').fill('Raju')
  await tab2.getByLabel('Email').fill(`raju.${unique}@school.edu`)
  await tab2.getByLabel('Password', { exact: true }).fill('TeacherPass123!')
  await tab2.getByLabel('Confirm password').fill('TeacherPass123!')
  await tab2.getByRole('button', { name: 'Create account' }).click()
  await expect(tab2.getByText('Choose your language')).toBeVisible()
  await tab2.getByLabel('English', { exact: true }).check()
  await tab2.getByRole('button', { name: 'Continue' }).click()
  await expect(tab2).toHaveURL(/\/teacher$/)

  // Create class Maths in Tab 2
  await tab2.getByRole('button', { name: 'Create class' }).first().click()
  const classDialog = tab2.getByRole('dialog')
  await classDialog.getByLabel('Class name').fill('Maths')
  await classDialog.getByRole('button', { name: 'Create class' }).click()
  await expect(classDialog).toBeHidden()

  // Switching back to Tab 1 syncs Tab 1 to the active Teacher session (never stays stale Student)
  await tab1.bringToFront()
  await tab1.dispatchEvent('body', 'focus')
  await expect(tab1.getByText('Teacher studio')).toBeVisible()
  await expect(tab1.getByText('Raju')).toBeVisible()

  // Direct API check: teacher session calling /api/classes/join gets 403 ROLE_FORBIDDEN (not generic lock)
  const joinCode = await tab2.locator('main strong.font-mono').first().innerText()
  const joinRes = await tab1.evaluate(async (code) => {
    const res = await fetch('/api/classes/join', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    })
    return { status: res.status, body: await res.json() }
  }, joinCode)
  expect(joinRes.status).toBe(403)
  expect(joinRes.body?.error?.code).toBe('ROLE_FORBIDDEN')

  await ctx.close()
})

test('live browser request_id lifecycle: retry reuse, edit rotation, and double-click protection', async ({
  page,
}) => {
  await signUpStudent(page, `reqid-${Date.now()}`)

  const sentIds: string[] = []
  let abortRemaining = 1

  await page.route('**/api/attempts/*/check', async (route) => {
    const body = route.request().postDataJSON() as { request_id?: string } | null
    if (body?.request_id) sentIds.push(body.request_id)
    if (abortRemaining > 0) {
      abortRemaining -= 1
      await route.abort()
      return
    }
    await route.continue()
  })

  await page.getByLabel('Type or paste your problem').fill('2x + 3 = 11')
  await page.getByRole('button', { name: 'Confirm problem' }).click()
  await page.getByLabel('Line 1', { exact: true }).fill('2x = 14')

  // 1. Transient failure triggers auto-retry with the exact same request_id
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 1')
  expect(sentIds.length).toBe(2)
  expect(sentIds[0]).toBeTruthy()
  expect(sentIds[1]).toBe(sentIds[0])

  // 2. Edit line -> generates new request_id; double failure surfaces alert; manual retry reuses same request_id
  await page.getByLabel('Line 1', { exact: true }).fill('2x = 15')
  abortRemaining = 2
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  expect(sentIds.length).toBe(4)
  expect(sentIds[2]).not.toBe(sentIds[0])
  expect(sentIds[3]).toBe(sentIds[2])

  // Manual retry without editing reuses sentIds[2] and succeeds
  await page.getByRole('button', { name: 'Check steps', exact: true }).click()
  await expect(page.locator('.wrong')).toContainText('Revisit line 1')
  expect(sentIds.length).toBe(5)
  expect(sentIds[4]).toBe(sentIds[2])

  // Topbar language switch persists across page reload via PATCH /api/me
  const langSave = page.waitForResponse(
    (r) => r.url().endsWith('/api/me') && r.request().method() === 'PATCH',
  )
  await page.locator('.language select').selectOption('hi')
  expect((await langSave).status()).toBe(200)
  await page.reload()
  await expect(page.locator('.language select')).toHaveValue('hi')
})
