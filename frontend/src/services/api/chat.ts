import { z } from 'zod'
import { fixtureMode, request } from './http'
import type { Language } from './session'

const chatMessageSchema = z.object({
  id: z.number(),
  role: z.enum(['user', 'assistant']),
  intent: z.string().nullable().optional(),
  content: z.string(),
  structured: z.record(z.string(), z.unknown()).nullable().optional(),
  createdAt: z.string(),
})
export type ChatMessage = z.infer<typeof chatMessageSchema>

const conversationSummarySchema = z.object({
  id: z.string(),
  title: z.string(),
  mode: z.enum(['private', 'assignment']),
  attemptId: z.string().nullable().optional(),
  problemText: z.string(),
  topic: z.string().nullable().optional(),
  language: z.enum(['en', 'hi']),
  updatedAt: z.string(),
})
export type ConversationSummary = z.infer<typeof conversationSummarySchema>

const chatTurnSchema = z.object({
  conversationId: z.string(),
  intent: z.string(),
  usedSympy: z.boolean(),
  reasoningSource: z.string(),
  answerLocked: z.boolean(),
  reply: z.string(),
  topic: z.string().nullable().optional(),
  teachingMode: z.string().optional().default('socratic'),
  provenance: z.string().optional().default('gemini_explanation'),
  stepVerdicts: z
    .array(z.record(z.string(), z.unknown()))
    .optional()
    .default([]),
  verification: z.record(z.string(), z.unknown()).nullable().optional(),
  conversation: conversationSummarySchema,
  messages: z.array(chatMessageSchema),
})
export type ChatTurnResponse = z.infer<typeof chatTurnSchema>

const analyticsSchema = z.object({
  scope: z.literal('personal_private'),
  problemsAttempted: z.number(),
  problemsCompleted: z.number(),
  verifiedCorrectSolutions: z.number(),
  totalChecks: z.number(),
  accuracyRate: z.number(),
  conversationsCount: z.number(),
  activityOverTime: z.array(
    z.object({
      date: z.string(),
      attempts: z.number(),
      checks: z.number(),
    }),
  ),
  mistakeCategories: z.array(
    z.object({
      label: z.string(),
      key: z.string(),
      count: z.number(),
    }),
  ),
  topicBreakdown: z.array(
    z.object({
      label: z.string(),
      key: z.string(),
      count: z.number(),
    }),
  ),
  recentProblems: z.array(
    z.object({
      id: z.string(),
      problemText: z.string(),
      topic: z.string(),
      status: z.string(),
      attemptCount: z.number(),
      latestOutcome: z.string().nullable().optional(),
      updatedAt: z.string().nullable().optional(),
    }),
  ),
})
export type PersonalPracticeAnalytics = z.infer<typeof analyticsSchema>

export const chatApi = {
  async sendMessage(payload: {
    conversationId?: string | null
    attemptId?: string | null
    message: string
    problemText?: string
    workingLines?: string[]
    answerLocked?: boolean
    language: Language
    mode?: 'private' | 'assignment'
    teachingMode?:
      | 'beginner'
      | 'socratic'
      | 'exam_prep'
      | 'revision'
      | 'deep_learning'
      | 'challenge'
      | 'teacher'
  }): Promise<ChatTurnResponse> {
    if (fixtureMode) {
      const now = new Date().toISOString()
      const lower = payload.message.toLowerCase()
      const isNatural = lower.includes('natural')
      const reply = isNatural
        ? 'A natural number is a positive counting number: 1, 2, 3, 4, ...'
        : 'Enter an equation or working step to verify, or ask a concept question!'
      const convId = payload.conversationId || 'fixture-chat-1'
      return {
        conversationId: convId,
        intent: isNatural ? 'math_definition' : 'conceptual_question',
        usedSympy: false,
        reasoningSource: 'deterministic_fallback',
        answerLocked: payload.answerLocked ?? true,
        reply,
        topic: isNatural ? 'natural_numbers' : 'general_math',
        teachingMode: payload.teachingMode ?? 'socratic',
        provenance:
          payload.answerLocked && lower.includes('answer')
            ? 'answer_locked'
            : 'gemini_explanation',
        stepVerdicts: [],
        verification: null,
        conversation: {
          id: convId,
          title: payload.problemText || payload.message.slice(0, 60),
          mode: payload.mode ?? 'private',
          attemptId: payload.attemptId ?? null,
          problemText: payload.problemText ?? '',
          topic: isNatural ? 'natural_numbers' : 'general_math',
          language: payload.language,
          updatedAt: now,
        },
        messages: [
          {
            id: 1,
            role: 'user',
            intent: isNatural ? 'math_definition' : 'conceptual_question',
            content: payload.message,
            structured: null,
            createdAt: now,
          },
          {
            id: 2,
            role: 'assistant',
            intent: isNatural ? 'math_definition' : 'conceptual_question',
            content: reply,
            structured: {
              usedSympy: false,
              reasoningSource: 'deterministic_fallback',
            },
            createdAt: now,
          },
        ],
      }
    }
    return request('/api/tutor/chat', 'POST', chatTurnSchema, payload)
  },

  async personalAnalytics(
    role: 'student' | 'teacher',
    signal?: AbortSignal,
  ): Promise<PersonalPracticeAnalytics> {
    if (fixtureMode) {
      return {
        scope: 'personal_private',
        problemsAttempted: 0,
        problemsCompleted: 0,
        verifiedCorrectSolutions: 0,
        totalChecks: 0,
        accuracyRate: 0,
        conversationsCount: 0,
        activityOverTime: [],
        mistakeCategories: [],
        topicBreakdown: [],
        recentProblems: [],
      }
    }
    const path =
      role === 'teacher'
        ? '/api/teacher/practice/analytics'
        : '/api/practice/analytics'
    return request(path, 'GET', analyticsSchema, undefined, signal)
  },
}
