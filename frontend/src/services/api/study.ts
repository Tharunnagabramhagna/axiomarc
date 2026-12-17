import { z } from 'zod'
import { request, ApiError, fixtureMode, randomId } from './http'
import type { Language } from './session'

import { attempt, work, type Attempt, type Work } from './work'
export { attempt, type Work, type Attempt } from './work'

const extractedLineItem = z.object({
  id: z.string(),
  lineNumber: z.number().int().positive(),
  text: z.string(),
  uncertain: z.boolean().default(false),
  uncertainSymbols: z.array(z.string()).default([]),
  reason: z.string().nullable().optional(),
})
export type ExtractedLineItem = z.infer<typeof extractedLineItem>

const transcription = z.object({
  problem: z.string().min(1),
  lines: z.array(z.string()),
  uncertain: z.array(z.string().min(1)),
  lineItems: z.array(extractedLineItem).optional(),
})
export type Transcription = z.infer<typeof transcription>

const liveSummary = z.object({
  id: z.string().min(1),
  mode: z.enum(['class', 'private']),
  assignmentId: z.string().nullable().optional(),
  questionId: z.string().nullable().optional(),
  problemText: z.string(),
  lines: z.array(z.string()),
  isConfirmed: z.boolean().optional(),
  status: z.enum(['draft', 'in_progress', 'submitted']),
  version: z.number().int().min(1),
})

const liveHistory = z.object({
  mode: z.enum(['class', 'private']),
  items: z.array(liveSummary),
})

const liveExtract = z.object({
  extractionStatus: z.enum(['extracted', 'unreadable', 'unavailable']),
  problemText: z.string(),
  equations: z.array(z.string()),
  lines: z.array(z.string()),
  lineItems: z.array(extractedLineItem).optional(),
  uncertainSpans: z.array(
    z.object({
      line: z.number().int().positive(),
      text: z.string().min(1),
      reason: z.string().nullable().optional(),
    }),
  ),
  fallbackReason: z.string().nullable().optional(),
})

async function optimizeExtractionImage(file: File): Promise<File> {
  if (typeof document === 'undefined' || typeof Image === 'undefined') {
    return file
  }
  const url = URL.createObjectURL(file)
  try {
    const img = new Image()
    img.src = url
    await img.decode()
    const maxDim = Math.max(img.naturalWidth, img.naturalHeight)
    if (!maxDim || (maxDim <= 1600 && file.size <= 600 * 1024)) {
      return file
    }
    const scale = Math.min(1, 1600 / maxDim)
    const width = Math.max(1, Math.round(img.naturalWidth * scale))
    const height = Math.max(1, Math.round(img.naturalHeight * scale))
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (!ctx) return file
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, width, height)
    ctx.drawImage(img, 0, 0, width, height)
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, 'image/jpeg', 0.85),
    )
    if (!blob || !blob.size || blob.size >= file.size) {
      return file
    }
    const baseName = file.name.replace(/\.[^.]+$/, '') || 'photo'
    return new File([blob], `${baseName}.jpg`, { type: 'image/jpeg' })
  } catch {
    return file
  } finally {
    URL.revokeObjectURL(url)
  }
}

const liveReveal = z.object({
  attemptId: z.string(),
  answerLocked: z.boolean(),
  finalAnswer: z.string().nullable().optional(),
  reason: z.string().nullable().optional(),
})

const liveSubmit = z.object({
  attemptId: z.string(),
  status: z.enum(['draft', 'in_progress', 'submitted']),
  version: z.number().int().min(1).optional(),
})

function toAttempt(summary: z.infer<typeof liveSummary>): Attempt {
  return {
    id: summary.id,
    problem: summary.problemText,
    lines: summary.lines.length ? summary.lines : [''],
    task:
      summary.mode === 'class'
        ? (summary.assignmentId ?? 'class') + ':' + (summary.questionId ?? '0')
        : null,
    version: summary.version,
    submitted: summary.status === 'submitted',
  }
}

function extractEquations(problemText: string): string[] {
  const trimmed = problemText.trim()
  if (!trimmed || !trimmed.includes('=')) return []
  return [trimmed]
}

const checkOutcome = z.enum([
  'valid_so_far',
  'first_incorrect_line',
  'incomplete_solution',
  'complete_and_correct',
  'unverified',
])
export type CheckOutcome = z.infer<typeof checkOutcome>

const incorrect = z.object({
  status: z.literal('incorrect'),
  firstWrongLine: z.number().int().positive(),
  category: z.string().min(1),
  hint: z.string().min(1),
  answerLocked: z.boolean(),
  explanation: z.string().optional(),
  verification: z.string().optional(),
  outcome: checkOutcome.optional(),
  outcomeLabel: z.string().optional(),
  domain: z.string().optional(),
})
const liveCheck = z.discriminatedUnion('status', [
  z.object({
    status: z.literal('incorrect'),
    outcome: checkOutcome.optional(),
    outcomeLabel: z.string().nullable().optional(),
    firstWrongLine: z.number().int().positive(),
    category: z.string().min(1).nullable().optional(),
    categoryLabel: z.string().nullable().optional(),
    hint: z.string().min(1).nullable().optional(),
    answerLocked: z.boolean(),
    explanation: z.string().nullable().optional(),
    nextAction: z.string().nullable().optional(),
    domain: z.string().optional(),
    verification: z.string().nullable().optional(),
    attemptCount: z.number().int().nonnegative().optional(),
    hintProgress: z.number().int().nonnegative().optional(),
    hintLadderCompleted: z.boolean().optional(),
  }),
  z.object({
    status: z.literal('incomplete'),
    outcome: checkOutcome.optional(),
    outcomeLabel: z.string().nullable().optional(),
    category: z.string().nullable().optional(),
    categoryLabel: z.string().nullable().optional(),
    hint: z.string().nullable().optional(),
    answerLocked: z.boolean(),
    explanation: z.string().nullable().optional(),
    nextAction: z.string().nullable().optional(),
    domain: z.string().optional(),
    attemptCount: z.number().int().nonnegative().optional(),
    hintProgress: z.number().int().nonnegative().optional(),
    hintLadderCompleted: z.boolean().optional(),
  }),
  z.object({
    status: z.literal('correct'),
    outcome: checkOutcome.optional(),
    outcomeLabel: z.string().nullable().optional(),
    explanation: z.string().nullable().optional(),
    domain: z.string().optional(),
    answerLocked: z.boolean(),
  }),
  z.object({
    status: z.literal('unverified'),
    outcome: checkOutcome.optional(),
    outcomeLabel: z.string().nullable().optional(),
    explanation: z.string().nullable().optional(),
    nextAction: z.string().nullable().optional(),
    domain: z.string().optional(),
    answerLocked: z.boolean(),
  }),
])
const feedback = z.discriminatedUnion('status', [
  incorrect,
  z.object({
    status: z.literal('incomplete'),
    outcome: checkOutcome.optional(),
    outcomeLabel: z.string().optional(),
    hint: z.string().optional(),
    explanation: z.string().optional(),
    nextAction: z.string().optional(),
    domain: z.string().optional(),
    answerLocked: z.boolean(),
  }),
  z.object({
    status: z.literal('correct'),
    outcome: checkOutcome.optional(),
    outcomeLabel: z.string().optional(),
    explanation: z.string().optional(),
    domain: z.string().optional(),
    answerLocked: z.boolean(),
  }),
  z.object({
    status: z.literal('unsupported'),
    answerLocked: z.literal(true),
    explanation: z.string().optional(),
    nextAction: z.string().optional(),
    domain: z.string().optional(),
  }),
])
export type Feedback = z.infer<typeof feedback>
export async function scenario<T>(
  path: string,
  schema: z.ZodType<T>,
  payload?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  if (!fixtureMode) throw new ApiError('unavailable')
  return request(
    '/__fixtures/' + path,
    payload === undefined ? 'GET' : 'POST',
    schema,
    payload,
    signal,
  )
}
export const study = {
  load: async (id: string, signal: AbortSignal) => {
    if (fixtureMode) return scenario('load', attempt, { id }, signal)
    const raw = await request(
      '/api/attempts/' + encodeURIComponent(id),
      'GET',
      liveSummary,
      undefined,
      signal,
    )
    return toAttempt(raw)
  },
  task: async (task: string, signal: AbortSignal) => {
    if (fixtureMode) return scenario('task', attempt, { task }, signal)
    const raw = await request(
      '/api/attempts/task',
      'POST',
      liveSummary,
      { task },
      signal,
    )
    return toAttempt(raw)
  },
  history: async (assigned: boolean, signal: AbortSignal) => {
    if (fixtureMode)
      return scenario('history', attempt.array(), { assigned }, signal)
    const raw = await request(
      '/api/history?mode=' + (assigned ? 'class' : 'private'),
      'GET',
      liveHistory,
      undefined,
      signal,
    )
    return raw.items.map(toAttempt)
  },
  example: (name: string, signal?: AbortSignal) =>
    scenario('example', work, { name }, signal),
  save: async (
    value: Work,
    id: string,
    version: number,
    signal?: AbortSignal,
  ) => {
    if (fixtureMode)
      return scenario('save', attempt, { ...value, id, version }, signal)
    const cleanLines = value.lines.map((l) => l.trim()).filter(Boolean)
    const equations = extractEquations(value.problem)
    if (version === 0) {
      const created = await request(
        '/api/attempts',
        'POST',
        liveSummary,
        {
          id,
          mode: 'private',
          problemText: value.problem.trim(),
          equations,
          lines: cleanLines,
        },
        signal,
      )
      const confirmed = await request(
        '/api/attempts/' + encodeURIComponent(created.id) + '/confirm',
        'POST',
        liveSummary,
        {
          problemText: value.problem.trim(),
          equations,
          lines: cleanLines,
        },
        signal,
      )
      return toAttempt(confirmed)
    }
    const updated = await request(
      '/api/attempts/' + encodeURIComponent(id),
      'PATCH',
      liveSummary,
      {
        problemText: value.problem.trim(),
        equations,
        lines: cleanLines,
        expectedVersion: version,
      },
      signal,
    )
    return toAttempt(updated)
  },
  submit: async (id: string, version: number, signal?: AbortSignal) => {
    if (fixtureMode) return scenario('submit', attempt, { id, version }, signal)
    await request(
      '/api/attempts/' + encodeURIComponent(id) + '/submit',
      'POST',
      liveSubmit,
      undefined,
      signal,
    )
    const latest = await request(
      '/api/attempts/' + encodeURIComponent(id),
      'GET',
      liveSummary,
      undefined,
      signal,
    )
    return toAttempt(latest)
  },
  extract: async (file: File, signal: AbortSignal) => {
    const form = new FormData()
    if (fixtureMode) {
      form.append('image', file)
      return scenario('extract', transcription, form, signal)
    }
    const prepared = await optimizeExtractionImage(file)
    if (signal.aborted) {
      throw new DOMException('Aborted', 'AbortError')
    }
    form.append('file', prepared)
    const raw = await request(
      '/api/tutor/extract',
      'POST',
      liveExtract,
      form,
      signal,
      45000,
    )
    if (raw.extractionStatus === 'unreadable') {
      throw new ApiError('unreadable', 422)
    }
    if (raw.extractionStatus === 'unavailable') {
      if (raw.fallbackReason === 'timeout') {
        throw new ApiError('timeout', 504)
      }
      throw new ApiError('unavailable', 503)
    }
    const problem =
      raw.problemText.trim() || raw.equations[0]?.trim() || raw.lines[0] || ''
    if (!problem) {
      throw new ApiError('unreadable', 422)
    }
    const lineItems: ExtractedLineItem[] =
      raw.lineItems && raw.lineItems.length > 0
        ? raw.lineItems
        : raw.lines.map((text, idx) => {
            const lineNum = idx + 1
            const spans = raw.uncertainSpans.filter((s) => s.line === lineNum)
            return {
              id: `line-${lineNum}`,
              lineNumber: lineNum,
              text,
              uncertain: spans.length > 0,
              uncertainSymbols: spans.map((s) => s.text),
              reason: spans.find((s) => s.reason)?.reason ?? null,
            }
          })
    return {
      problem,
      lines: raw.lines,
      uncertain: raw.uncertainSpans.map((s) => s.text),
      lineItems,
    }
  },
  async check(
    id: string,
    lines: string[],
    language: Language,
    signal: AbortSignal,
    isFinal = false,
    requestId = randomId(),
  ): Promise<Feedback> {
    let result: Feedback
    if (fixtureMode) {
      result = await scenario(
        'check/' + encodeURIComponent(id),
        feedback,
        isFinal ? { lines, language, isFinal } : { lines, language },
        signal,
      )
    } else {
      const payload = { request_id: requestId, lines, language, isFinal }
      const url = '/api/attempts/' + encodeURIComponent(id) + '/check'
      let raw: z.infer<typeof liveCheck>
      try {
        raw = await request(url, 'POST', liveCheck, payload, signal)
      } catch (err) {
        const transient =
          err instanceof ApiError &&
          (err.code === 'offline' ||
            err.code === 'timeout' ||
            err.status === 502 ||
            err.status === 503 ||
            err.status === 504)
        if (!transient || signal.aborted) throw err
        await new Promise((resolve) => setTimeout(resolve, 150))
        if (signal.aborted) throw err
        raw = await request(url, 'POST', liveCheck, payload, signal)
      }
      if (raw.status === 'unverified') {
        result = {
          status: 'unsupported',
          answerLocked: true,
          ...(raw.explanation ? { explanation: raw.explanation } : {}),
          ...(raw.nextAction ? { nextAction: raw.nextAction } : {}),
          ...(raw.domain ? { domain: raw.domain } : {}),
        }
      } else if (raw.status === 'correct') {
        result = {
          status: 'correct',
          answerLocked: raw.answerLocked,
          ...(raw.outcome ? { outcome: raw.outcome } : {}),
          ...(raw.outcomeLabel ? { outcomeLabel: raw.outcomeLabel } : {}),
          ...(raw.explanation ? { explanation: raw.explanation } : {}),
          ...(raw.domain ? { domain: raw.domain } : {}),
        }
      } else if (raw.status === 'incomplete') {
        const revealReady =
          !raw.answerLocked ||
          raw.hintLadderCompleted === true ||
          (raw.attemptCount ?? 0) >= 3
        result = {
          status: 'incomplete',
          answerLocked: !revealReady,
          ...(raw.outcome ? { outcome: raw.outcome } : {}),
          ...(raw.outcomeLabel ? { outcomeLabel: raw.outcomeLabel } : {}),
          ...(raw.hint ? { hint: raw.hint } : {}),
          ...(raw.explanation ? { explanation: raw.explanation } : {}),
          ...(raw.nextAction ? { nextAction: raw.nextAction } : {}),
          ...(raw.domain ? { domain: raw.domain } : {}),
        }
      } else {
        const revealReady =
          !raw.answerLocked ||
          raw.hintLadderCompleted === true ||
          (raw.attemptCount ?? 0) >= 3
        result = {
          status: 'incorrect',
          firstWrongLine: raw.firstWrongLine,
          category: raw.categoryLabel ?? raw.category ?? 'ERROR',
          hint: raw.hint ?? '',
          answerLocked: !revealReady,
          ...(raw.outcome ? { outcome: raw.outcome } : {}),
          ...(raw.outcomeLabel ? { outcomeLabel: raw.outcomeLabel } : {}),
          ...(raw.explanation ? { explanation: raw.explanation } : {}),
          ...(raw.verification ? { verification: raw.verification } : {}),
          ...(raw.domain ? { domain: raw.domain } : {}),
        }
        if (!result.hint) throw new ApiError('invalid')
      }
    }
    if (result.status === 'incorrect' && result.firstWrongLine > lines.length)
      throw new ApiError('invalid')
    return result
  },
  async reveal(id: string, signal: AbortSignal) {
    if (fixtureMode) {
      return scenario(
        'reveal/' + encodeURIComponent(id),
        z.object({ answerLocked: z.literal(false), answer: z.string().min(1) }),
        {},
        signal,
      )
    }
    const raw = await request(
      '/api/attempts/' + encodeURIComponent(id) + '/reveal',
      'POST',
      liveReveal,
      {},
      signal,
    )
    if (raw.answerLocked || !raw.finalAnswer) {
      throw new ApiError('answer_locked', 403)
    }
    return {
      answerLocked: false as const,
      answer: raw.finalAnswer,
    }
  },
}
