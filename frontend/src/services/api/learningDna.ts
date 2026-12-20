import { z } from 'zod'
import { fixtureMode, request } from './http'
import type { Language } from './session'

export const teachingModeSchema = z.enum([
  'beginner',
  'socratic',
  'exam_prep',
  'revision',
  'deep_learning',
  'challenge',
  'teacher',
])
export type TeachingMode = z.infer<typeof teachingModeSchema>

export const provenanceSchema = z.enum([
  'sympy_verified',
  'partially_verified',
  'incorrect_step',
  'gemini_explanation',
  'needs_clarification',
  'verification_unavailable',
  'answer_locked',
])
export type VerificationProvenance = z.infer<typeof provenanceSchema>

const teachingModeItemSchema = z.object({
  id: teachingModeSchema,
  label: z.string(),
  description: z.string(),
})

const mistakeCardSchema = z.object({
  category: z.string(),
  label: z.string(),
  occurrenceCount: z.number(),
  affectedProblems: z.number(),
  totalAssessedProblems: z.number(),
  observationPeriodDays: z.number(),
  status: z.enum(['observed_once', 'recurring', 'improving', 'resolved']),
  consecutiveCleanAfter: z.number(),
  lastTopicId: z.string().nullable().optional(),
  lastConceptId: z.string().nullable().optional(),
  recommendedAction: z.string(),
  evidenceNote: z.string(),
  firstSeenAt: z.string(),
  lastSeenAt: z.string(),
})

const recommendationSchema = z.object({
  id: z.string(),
  conceptId: z.string(),
  topicId: z.string(),
  title: z.string(),
  difficulty: z.enum(['foundational', 'standard', 'challenge']),
  reason: z.string(),
  practicePrompt: z.string(),
  verifiedPrompt: z.boolean(),
  mistakeFocus: z.string().nullable().optional(),
})

const atlasNodeSchema = z.object({
  id: z.string(),
  topicId: z.string(),
  topicLabel: z.string(),
  title: z.string(),
  summary: z.string(),
  prerequisites: z.array(z.string()),
  verifierSupported: z.boolean(),
  difficulty: z.enum(['foundational', 'standard', 'challenge']),
  state: z.enum([
    'not_assessed',
    'learning',
    'developing',
    'proficient',
    'strong_evidence',
  ]),
  masteryScore: z.number().nullable(),
  evidenceCount: z.number(),
  distinctProblems: z.number(),
  correctCount: z.number(),
  incorrectCount: z.number(),
  hintAssistedCount: z.number(),
  recurringMistakes: z.number(),
  commonMistakes: z.array(z.string()),
  recommendedPracticePrompt: z.string(),
  disclaimer: z.string(),
})
export type KnowledgeAtlasNode = z.infer<typeof atlasNodeSchema>

const learningDnaSchema = z.object({
  scope: z.literal('personal_private'),
  taxonomyVersion: z.string(),
  teachingMode: teachingModeSchema,
  personalizationEnabled: z.boolean(),
  hasSufficientEvidence: z.boolean(),
  totalVerifiedEvents: z.number(),
  totalAssessedProblems: z.number(),
  verifiedCompleteCount: z.number(),
  strengths: z.array(z.string()),
  weakConcepts: z.array(z.string()),
  recentImprovement: z.string().nullable(),
  mistakeDNA: z.array(mistakeCardSchema),
  mistakeTrend: z.array(
    z.object({
      date: z.string(),
      errors: z.number(),
      cleanChecks: z.number(),
    }),
  ),
  recommendations: z.array(recommendationSchema),
  knowledgeAtlas: z.array(atlasNodeSchema),
  teachingModes: z.array(teachingModeItemSchema),
  recentEvents: z.array(z.record(z.string(), z.unknown())),
  disclaimer: z.string(),
})
export type LearningDNAData = z.infer<typeof learningDnaSchema>

const graphPointSchema = z.object({ x: z.number(), y: z.number() })
const graphResponseSchema = z.object({
  status: z.enum(['ok', 'blocked_answer_lock']),
  answerLocked: z.boolean(),
  isIllustrative: z.boolean(),
  xMin: z.number(),
  xMax: z.number(),
  yMin: z.number(),
  yMax: z.number(),
  curves: z.array(
    z.object({
      label: z.string(),
      expression: z.string(),
      color: z.string(),
      category: z.string(),
      segments: z.array(z.array(graphPointSchema)),
      undefinedCount: z.number(),
    }),
  ),
  intersections: z.array(graphPointSchema),
  roots: z.array(graphPointSchema),
  message: z.string().nullable().optional(),
  accessibleDescription: z.string(),
})
export type GraphEvaluateData = z.infer<typeof graphResponseSchema>

const motionResponseSchema = z.object({
  problemText: z.string(),
  answerLocked: z.boolean(),
  isIllustrative: z.boolean(),
  verificationState: provenanceSchema,
  frames: z.array(
    z.object({
      stepNumber: z.number(),
      expression: z.string(),
      operationLabel: z.string(),
      explanation: z.string(),
      status: z.enum([
        'anchor',
        'verified',
        'incorrect',
        'unverified',
        'stopped_locked',
      ]),
      highlightHint: z.string().nullable().optional(),
    }),
  ),
  notice: z.string().nullable().optional(),
})
export type MathMotionData = z.infer<typeof motionResponseSchema>

const replaySummarySchema = z.object({
  attemptId: z.string(),
  mode: z.enum(['private', 'class']),
  problemText: z.string(),
  status: z.string(),
  attemptCount: z.number(),
  answerLocked: z.boolean(),
  eventCount: z.number(),
  mistakeCount: z.number(),
  latestOutcome: z.string().nullable().optional(),
  updatedAt: z.string().nullable().optional(),
})
export type ReplayAttemptSummary = z.infer<typeof replaySummarySchema>

const replayDetailSchema = z.object({
  attemptId: z.string(),
  mode: z.enum(['private', 'class']),
  problemText: z.string(),
  status: z.string(),
  answerLocked: z.boolean(),
  timeline: z.array(
    z.object({
      id: z.string(),
      source: z.enum([
        'recorded_check',
        'recorded_event',
        'retrospective_note',
      ]),
      timestamp: z.string().nullable().optional(),
      stepLabel: z.string(),
      workingLines: z.array(z.string()),
      outcome: z.string().nullable().optional(),
      provenance: provenanceSchema,
      firstWrongLine: z.number().nullable().optional(),
      mistakeCategory: z.string().nullable().optional(),
      mistakeCategoryLabel: z.string().nullable().optional(),
      hint: z.string().nullable().optional(),
      explanation: z.string().nullable().optional(),
      attemptNumber: z.number().nullable().optional(),
    }),
  ),
  summaryNote: z.string(),
})
export type ReplayDetailData = z.infer<typeof replayDetailSchema>

const FIXTURE_MODES = [
  { id: 'beginner', label: 'Beginner', description: 'Simple explanations.' },
  { id: 'socratic', label: 'Socratic', description: 'Guiding questions.' },
  { id: 'exam_prep', label: 'Exam Prep', description: 'Exam-oriented tips.' },
  { id: 'revision', label: 'Revision', description: 'Concise summaries.' },
  {
    id: 'deep_learning',
    label: 'Deep Learning',
    description: 'Detailed reasoning.',
  },
  { id: 'challenge', label: 'Challenge', description: 'Higher rigor.' },
  { id: 'teacher', label: 'Teacher', description: 'Teaching perspective.' },
] as const

let fixtureTeachingMode: TeachingMode = 'socratic'
let fixturePersonalization = true

function buildFixtureDna(): LearningDNAData {
  return {
    scope: 'personal_private',
    taxonomyVersion: 'v1.0',
    teachingMode: fixtureTeachingMode,
    personalizationEnabled: fixturePersonalization,
    hasSufficientEvidence: false,
    totalVerifiedEvents: 0,
    totalAssessedProblems: 0,
    verifiedCompleteCount: 0,
    strengths: [],
    weakConcepts: [],
    recentImprovement: null,
    mistakeDNA: [],
    mistakeTrend: [],
    recommendations: [
      {
        id: 'starter:linear_equations',
        conceptId: 'linear_equations',
        topicId: 'linear',
        title: 'One-variable linear equations',
        difficulty: 'foundational',
        reason:
          'Neutral starter recommendation — no verified learning evidence recorded yet.',
        practicePrompt: '2x + 3 = 11',
        verifiedPrompt: true,
      },
    ],
    knowledgeAtlas: [
      {
        id: 'signed_numbers',
        topicId: 'foundations',
        topicLabel: 'Foundations',
        title: 'Signed numbers & transposition',
        summary: 'Tracking signs accurately when moving terms across =.',
        prerequisites: [],
        verifierSupported: true,
        difficulty: 'foundational',
        state: 'not_assessed',
        masteryScore: null,
        evidenceCount: 0,
        distinctProblems: 0,
        correctCount: 0,
        incorrectCount: 0,
        hintAssistedCount: 0,
        recurringMistakes: 0,
        commonMistakes: ['SIGN_ERROR'],
        recommendedPracticePrompt: 'x + 7 = 3',
        disclaimer:
          'Estimate based solely on verified practice evidence — not a guarantee of exam performance.',
      },
      {
        id: 'linear_equations',
        topicId: 'linear',
        topicLabel: 'Linear Equations',
        title: 'One-variable linear equations',
        summary: 'Isolating variables with balanced inverse operations.',
        prerequisites: ['signed_numbers'],
        verifierSupported: true,
        difficulty: 'foundational',
        state: 'not_assessed',
        masteryScore: null,
        evidenceCount: 0,
        distinctProblems: 0,
        correctCount: 0,
        incorrectCount: 0,
        hintAssistedCount: 0,
        recurringMistakes: 0,
        commonMistakes: ['SIGN_ERROR', 'OPERATION_ERROR'],
        recommendedPracticePrompt: '2x + 3 = 11',
        disclaimer:
          'Estimate based solely on verified practice evidence — not a guarantee of exam performance.',
      },
    ],
    teachingModes: FIXTURE_MODES.map((m) => ({ ...m })),
    recentEvents: [],
    disclaimer:
      'Estimate based solely on verified practice evidence — not a guarantee of knowledge or exam performance.',
  }
}

export const learningDnaApi = {
  async getDashboard(
    language: Language,
    signal?: AbortSignal,
  ): Promise<LearningDNAData> {
    if (fixtureMode) return buildFixtureDna()
    return request(
      `/api/learning-dna?language=${language}`,
      'GET',
      learningDnaSchema,
      undefined,
      signal,
    )
  },

  async updatePreferences(
    payload: {
      teachingMode?: TeachingMode
      personalizationEnabled?: boolean
    },
    language: Language = 'en',
  ): Promise<LearningDNAData> {
    if (fixtureMode) {
      if (payload.teachingMode) fixtureTeachingMode = payload.teachingMode
      if (payload.personalizationEnabled !== undefined) {
        fixturePersonalization = payload.personalizationEnabled
      }
      return buildFixtureDna()
    }
    return request(
      `/api/learning-dna/preferences?language=${language}`,
      'PATCH',
      learningDnaSchema,
      payload,
    )
  },

  async resetProfile(language: Language = 'en'): Promise<LearningDNAData> {
    if (fixtureMode) return buildFixtureDna()
    return request(
      `/api/learning-dna/reset?language=${language}`,
      'POST',
      learningDnaSchema,
      {},
    )
  },

  async evaluateGraph(payload: {
    expressions: { expression: string; label?: string; color?: string }[]
    xMin: number
    xMax: number
    samples?: number
    attemptId?: string | null
    activeProblem?: string | null
    language: Language
  }): Promise<GraphEvaluateData> {
    if (fixtureMode) {
      const pts: { x: number; y: number }[] = []
      for (let i = 0; i <= 40; i++) {
        const x = payload.xMin + ((payload.xMax - payload.xMin) * i) / 40
        pts.push({ x: Number(x.toFixed(2)), y: Number((x * x - 1).toFixed(2)) })
      }
      return {
        status: 'ok',
        answerLocked: false,
        isIllustrative: true,
        xMin: payload.xMin,
        xMax: payload.xMax,
        yMin: -5,
        yMax: 15,
        curves: [
          {
            label: payload.expressions[0]?.label || 'y = x² - 1',
            expression: payload.expressions[0]?.expression || 'x^2 - 1',
            color: '#4f46e5',
            category: 'quadratic',
            segments: [pts],
            undefinedCount: 0,
          },
        ],
        intersections: [],
        roots: [
          { x: -1, y: 0 },
          { x: 1, y: 0 },
        ],
        accessibleDescription: 'Illustrative quadratic parabola y = x^2 - 1.',
      }
    }
    return request('/api/graph/evaluate', 'POST', graphResponseSchema, payload)
  },

  async buildMotion(payload: {
    problemText: string
    steps: string[]
    attemptId?: string | null
    useIllustrativePreset?: boolean
    language: Language
  }): Promise<MathMotionData> {
    if (fixtureMode) {
      return {
        problemText: '3x + 2 = 14',
        answerLocked: true,
        isIllustrative: true,
        verificationState: 'sympy_verified',
        frames: [
          {
            stepNumber: 1,
            expression: '3x + 2 = 14',
            operationLabel: 'Start equation',
            explanation: 'Illustrative balanced equation.',
            status: 'anchor',
          },
          {
            stepNumber: 2,
            expression: '3x = 12',
            operationLabel: 'Subtract 2 from both sides',
            explanation: 'Preserves equality on both sides.',
            status: 'verified',
          },
          {
            stepNumber: 3,
            expression: 'x = 4',
            operationLabel: 'Divide both sides by 3',
            explanation: 'Isolates x.',
            status: 'verified',
          },
        ],
        notice: 'Illustrative example animation.',
      }
    }
    return request('/api/motion/build', 'POST', motionResponseSchema, payload)
  },

  async listReplays(signal?: AbortSignal): Promise<ReplayAttemptSummary[]> {
    if (fixtureMode) return []
    return request(
      '/api/learning-dna/replay',
      'GET',
      z.array(replaySummarySchema),
      undefined,
      signal,
    )
  },

  async getReplay(
    attemptId: string,
    language: Language,
    signal?: AbortSignal,
  ): Promise<ReplayDetailData> {
    return request(
      `/api/learning-dna/replay/${encodeURIComponent(attemptId)}?language=${language}`,
      'GET',
      replayDetailSchema,
      undefined,
      signal,
    )
  },
}
