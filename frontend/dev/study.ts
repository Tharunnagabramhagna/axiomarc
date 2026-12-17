import { z } from 'zod'
import { attempt, type Attempt, type Work } from '../src/services/api/work.ts'

export type Send = (status: number, data?: unknown) => void
const examples = {
  linear: { problem: '2x+3=11', lines: ['2x+3=11', '2x=14'], task: null },
  quadratic: {
    problem: 'x² − 5x + 6 = 0',
    lines: [
      'x² − 5x + 6 = 0',
      'x² − 2x − 3x + 6 = 0',
      'x(x − 2) − 3(x + 2) = 0',
    ],
    task: null,
  },
}
const compact = (s: string) => s.replaceAll('−', '-').replaceAll(/\s/g, '')
const same = (a: string[], b: string[]) =>
  a.map(compact).join('\n') === b.map(compact).join('\n')
function match(value: Work) {
  for (const name of ['linear', 'quadratic'] as const) {
    const sample = examples[name]
    if (compact(sample.problem) !== compact(value.problem)) continue
    if (same(sample.lines, value.lines)) return { name, wrong: true }
    const corrected = [
      ...sample.lines.slice(0, -1),
      name === 'linear' ? '2x=8' : 'x(x-2)-3(x-2)=0',
    ]
    if (same(corrected, value.lines)) return { name, wrong: false }
  }
}

export function createStudy(question: (key: string) => string | undefined) {
  const saved = new Map<string, Attempt>()
  const hints = new Map<string, number>()
  const unlocked = new Set<string>()
  return (route: string, input: unknown, bytes: Buffer, send: Send) => {
    if (route === 'POST /example')
      return send(
        200,
        examples[
          z.object({ name: z.enum(['linear', 'quadratic']) }).parse(input).name
        ],
      )
    if (route === 'POST /extract') {
      // Deterministic upload scenarios only. No image content is persisted.
      if (
        !bytes.length ||
        /filename="[^"]*blur/i.test(bytes.subarray(0, 500).toString())
      )
        return send(422)
      return send(200, {
        ...examples.linear,
        problem: '2x+3=1l',
        uncertain: ['1l'],
      })
    }
    if (route === 'POST /history') {
      const { assigned } = z.object({ assigned: z.boolean() }).parse(input)
      return send(
        200,
        [...saved.values()].filter((row) => !!row.task === assigned).reverse(),
      )
    }
    if (route === 'POST /save') {
      const row = attempt.omit({ submitted: true }).parse(input)
      const prior = saved.get(row.id)
      if (!row.problem.trim() || !row.id) return send(400)
      if (
        (prior?.version ?? 0) !== row.version ||
        prior?.submitted ||
        (prior && prior.task !== row.task)
      )
        return send(409)
      if (row.task && question(row.task) !== row.problem) return send(403)
      if (
        row.task &&
        [...saved.values()].some((a) => a.task === row.task && a.id !== row.id)
      )
        return send(409)
      const data = { ...row, version: row.version + 1, submitted: false }
      saved.set(row.id, data)
      hints.delete(row.id)
      unlocked.delete(row.id)
      return send(200, data)
    }
    if (route === 'POST /task') {
      const { task } = z.object({ task: z.string() }).parse(input)
      const problem = question(task)
      if (!problem) return send(403)
      return send(
        200,
        [...saved.values()].find((a) => a.task === task) ?? {
          task,
          problem,
          id: crypto.randomUUID(),
          version: 0,
          submitted: false,
          lines: [''],
        },
      )
    }
    const id =
      route.startsWith('POST /check/') || route.startsWith('POST /reveal/')
        ? route.split('/')[2]
        : z.object({ id: z.string() }).parse(input).id
    const row = id ? saved.get(id) : undefined
    if (!row || (row.task && question(row.task) !== row.problem))
      return send(404)
    if (route === 'POST /load') return send(200, row)
    if (row.submitted) return send(409)
    if (route === 'POST /submit') {
      if (!row.task || !row.lines.every((l) => l.trim())) return send(403)
      if (
        row.version !== z.object({ version: z.number() }).parse(input).version
      )
        return send(409)
      row.submitted = true
      row.version++
      return send(200, row)
    }
    const sample = match(row)
    if (route.startsWith('POST /reveal/')) {
      if (!unlocked.has(row.id) || !sample) return send(403)
      // Server-only, fixed exercises. No general-purpose checker or answer store.
      const answer =
        sample.name === 'linear'
          ? 'x = ' + (11 - 3) / 2
          : 'x ∈ {' + [5 - 3, 6 / 2].join(', ') + '}'
      return send(200, { answerLocked: false, answer })
    }
    if (!route.startsWith('POST /check/')) return send(404)
    const { lines, language } = z
      .object({ lines: z.string().array(), language: z.enum(['hi', 'en']) })
      .parse(input)
    if (!same(row.lines, lines)) return send(409)
    if (!sample) return send(200, { status: 'unsupported', answerLocked: true })
    if (!sample.wrong)
      return send(200, {
        status: 'correct',
        outcome: 'valid_so_far',
        answerLocked: true,
      })
    const count = (hints.get(row.id) ?? 0) + 1
    hints.set(row.id, count)
    if (count >= 2) unlocked.add(row.id)
    const hi = language === 'hi'
    const linear = sample.name === 'linear'
    const hint = linear
      ? count === 1
        ? hi
          ? 'दोनों तरफ़ से क्या घटाएँगे?'
          : 'What should you subtract from both sides?'
        : hi
          ? '11 में से 3 घटाकर दाईं ओर फिर लिखें।'
          : 'Rewrite the right side as 11 minus 3.'
      : count === 1
        ? hi
          ? '−3 से गुणा करने पर क्या मिलेगा?'
          : 'What happens when you distribute −3?'
        : hi
          ? 'किस चिह्न से स्थिर पद +6 होगा?'
          : 'Which sign inside the bracket gives a constant of +6?'
    const explanation = linear
      ? hi
        ? '3 जोड़ने से बाईं ओर का +3 नहीं हटता।'
        : 'Adding 3 does not cancel the +3 on the left.'
      : hi
        ? 'दूसरे कोष्ठक से स्थिर पद का चिह्न बदल गया।'
        : 'The second bracket changes the sign of the constant term.'
    send(200, {
      status: 'incorrect',
      category: 'SIGN_ERROR',
      firstWrongLine: linear ? 2 : 3,
      hint,
      explanation,
      answerLocked: !unlocked.has(row.id),
    })
  }
}
