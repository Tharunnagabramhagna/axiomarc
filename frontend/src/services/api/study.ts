import { z } from 'zod'
import { request, ApiError, fixtureMode } from './http'
import type { Language } from './session'

import { attempt, work, type Work } from './work'
export { attempt, type Work, type Attempt } from './work'
const transcription = z.object({
  problem: z.string().min(1),
  lines: z.array(z.string()),
  uncertain: z.array(z.string().min(1)),
})
export type Transcription = z.infer<typeof transcription>
const incorrect = z.object({
  status: z.literal('incorrect'),
  firstWrongLine: z.number().int().positive(),
  category: z.string().min(1),
  hint: z.string().min(1),
  answerLocked: z.boolean(),
  explanation: z.string().optional(),
  verification: z.string().optional(),
})
const liveCheck = z.discriminatedUnion('status', [
  z.object({
    status: z.literal('incorrect'),
    firstWrongLine: z.number().int().positive(),
    category: z.string().min(1).nullable().optional(),
    categoryLabel: z.string().nullable().optional(),
    hint: z.string().min(1).nullable().optional(),
    answerLocked: z.boolean(),
    explanation: z.string().nullable().optional(),
    verification: z.string().nullable().optional(),
  }),
  z.object({
    status: z.literal('correct'),
    answerLocked: z.boolean(),
  }),
  z.object({
    status: z.literal('unverified'),
    answerLocked: z.boolean(),
  }),
])
const feedback = z.discriminatedUnion('status', [
  incorrect,
  z.object({ status: z.literal('correct'), answerLocked: z.boolean() }),
  z.object({ status: z.literal('unsupported'), answerLocked: z.literal(true) }),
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
  load: (id: string, signal: AbortSignal) =>
    scenario('load', attempt, { id }, signal),
  history: (assigned: boolean, signal: AbortSignal) =>
    scenario('history', attempt.array(), { assigned }, signal),
  example: (name: string, signal?: AbortSignal) =>
    scenario('example', work, { name }, signal),
  save: (value: Work, id: string, version: number, signal?: AbortSignal) =>
    scenario('save', attempt, { ...value, id, version }, signal),
  submit: (id: string, version: number, signal?: AbortSignal) =>
    scenario('submit', attempt, { id, version }, signal),
  extract: (file: File, signal: AbortSignal) => {
    const form = new FormData()
    form.append('image', file)
    return scenario('extract', transcription, form, signal)
  },
  async check(
    id: string,
    lines: string[],
    language: Language,
    signal: AbortSignal,
  ): Promise<Feedback> {
    let result: Feedback
    if (fixtureMode) {
      result = await scenario(
        'check/' + encodeURIComponent(id),
        feedback,
        { lines, language },
        signal,
      )
    } else {
      const raw = await request(
        '/api/attempts/' + encodeURIComponent(id) + '/check',
        'POST',
        liveCheck,
        { lines, language },
        signal,
      )
      if (raw.status === 'unverified') {
        result = { status: 'unsupported', answerLocked: true }
      } else if (raw.status === 'correct') {
        result = { status: 'correct', answerLocked: raw.answerLocked }
      } else {
        result = {
          status: 'incorrect',
          firstWrongLine: raw.firstWrongLine,
          category: raw.categoryLabel ?? raw.category ?? 'ERROR',
          hint: raw.hint ?? '',
          answerLocked: raw.answerLocked,
          ...(raw.explanation ? { explanation: raw.explanation } : {}),
          ...(raw.verification ? { verification: raw.verification } : {}),
        }
        if (!result.hint) throw new ApiError('invalid')
      }
    }
    if (result.status === 'incorrect' && result.firstWrongLine > lines.length)
      throw new ApiError('invalid')
    return result
  },
  async reveal(id: string, signal: AbortSignal) {
    if (!fixtureMode) throw new ApiError('unavailable')
    return scenario(
      'reveal/' + encodeURIComponent(id),
      z.object({ answerLocked: z.literal(false), answer: z.string().min(1) }),
      {},
      signal,
    )
  },
}
