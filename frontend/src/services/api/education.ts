import { z } from 'zod'
import { fixtureMode, request } from './http'
import type { Language } from './session'

const rubricCriterionSchema = z.object({
  id: z.string(),
  label: z.string(),
  maxMarks: z.number(),
  expectedEvidence: z.string().optional().default(''),
  alternativeMethods: z.array(z.string()).optional().default([]),
  dependsOn: z.array(z.string()).optional().default([]),
  followThrough: z.boolean().optional().default(false),
  requiresManualReview: z.boolean().optional().default(false),
})

export const questionItemSchema = z.object({
  id: z.string(),
  subject: z.string(),
  gradeLevel: z.string(),
  topicId: z.string(),
  conceptId: z.string(),
  difficulty: z.string(),
  questionType: z.string(),
  status: z.string(),
  source: z.string(),
  promptText: z.string(),
  options: z.array(z.string()),
  expectedAnswer: z.string().nullable().optional(),
  acceptedAnswers: z.array(z.string()).optional().default([]),
  domainNote: z.string(),
  solutionOutline: z.string().nullable().optional(),
  maxMarks: z.number(),
  verificationStatus: z.string(),
  verificationNote: z.string(),
  version: z.number(),
  rubric: z.array(rubricCriterionSchema).optional().default([]),
  createdAt: z.string(),
  updatedAt: z.string(),
  approvedAt: z.string().nullable().optional(),
})
export type QuestionItem = z.infer<typeof questionItemSchema>

const questionGenResponseSchema = z.object({
  createdCount: z.number(),
  verifiedCount: z.number(),
  needsReviewCount: z.number(),
  rejectedCount: z.number(),
  duplicateSkippedCount: z.number(),
  source: z.string(),
  questions: z.array(questionItemSchema),
  rejectedReasons: z.array(z.string()),
})

const studyTaskSchema = z.object({
  id: z.number(),
  scheduledDate: z.string(),
  topicId: z.string(),
  conceptId: z.string(),
  title: z.string(),
  taskType: z.string(),
  durationMinutes: z.number(),
  practicePrompt: z.string(),
  status: z.string(),
  reason: z.string(),
  orderIndex: z.number(),
  completedAt: z.string().nullable().optional(),
})

export const studyPlanSchema = z.object({
  id: z.string(),
  title: z.string(),
  subject: z.string(),
  examDate: z.string(),
  dailyMinutes: z.number(),
  sessionMinutes: z.number(),
  preferredDays: z.array(z.number()),
  difficultyPref: z.string(),
  topics: z.array(z.string()),
  goalsText: z.string(),
  status: z.string(),
  usesPersonalization: z.boolean(),
  summaryNote: z.string(),
  completedTasks: z.number(),
  totalTasks: z.number(),
  totalMinutesScheduled: z.number(),
  tasks: z.array(studyTaskSchema),
  createdAt: z.string(),
  updatedAt: z.string(),
})
export type StudyPlan = z.infer<typeof studyPlanSchema>

const examQuestionPublicSchema = z.object({
  snapshotId: z.number(),
  orderIndex: z.number(),
  promptText: z.string(),
  questionType: z.string(),
  options: z.array(z.string()),
  topicId: z.string(),
  conceptId: z.string(),
  difficulty: z.string(),
  maxMarks: z.number(),
  verificationStatus: z.string(),
  expectedAnswer: z.string().nullable().optional(),
  rubric: z.array(rubricCriterionSchema).optional().default([]),
})

export const examDefinitionSchema = z.object({
  id: z.string(),
  title: z.string(),
  subject: z.string(),
  gradeLevel: z.string(),
  topics: z.array(z.string()),
  difficulty: z.string(),
  mode: z.string(),
  status: z.string(),
  durationMinutes: z.number(),
  totalMarks: z.number(),
  hintsAllowed: z.boolean(),
  revealAfterSubmit: z.boolean(),
  classId: z.string().nullable().optional(),
  questionCount: z.number(),
  questions: z.array(examQuestionPublicSchema),
  createdAt: z.string(),
  publishedAt: z.string().nullable().optional(),
})
export type ExamDefinition = z.infer<typeof examDefinitionSchema>

const criterionMarkSchema = z.object({
  criterionId: z.string(),
  label: z.string(),
  awardedMarks: z.number(),
  maxMarks: z.number(),
  status: z.string(),
  evidence: z.string(),
  reason: z.string(),
})

export const examSessionSchema = z.object({
  id: z.string(),
  examId: z.string(),
  examTitle: z.string(),
  mode: z.string(),
  status: z.string(),
  attemptNumber: z.number(),
  startedAt: z.string(),
  expiresAt: z.string(),
  serverNow: z.string(),
  remainingSeconds: z.number(),
  submittedAt: z.string().nullable().optional(),
  totalScore: z.number().nullable().optional(),
  maxScore: z.number(),
  requiresManualReview: z.boolean(),
  hintsAllowed: z.boolean(),
  answerLocked: z.boolean(),
  questions: z.array(examQuestionPublicSchema),
  responses: z.array(
    z.object({
      id: z.number(),
      snapshotId: z.number(),
      orderIndex: z.number(),
      promptText: z.string(),
      questionType: z.string(),
      answerText: z.string(),
      workingLines: z.array(z.string()),
      version: z.number(),
      suggestedScore: z.number().nullable().optional(),
      approvedScore: z.number().nullable().optional(),
      maxScore: z.number(),
      status: z.string(),
      criterionMarks: z.array(criterionMarkSchema),
      feedbackText: z.string(),
      provenance: z.string(),
      expectedAnswer: z.string().nullable().optional(),
    }),
  ),
  evaluationSummary: z.record(z.string(), z.unknown()),
})
export type ExamSession = z.infer<typeof examSessionSchema>

export const examReadinessSchema = z.object({
  usesPersonalization: z.boolean(),
  hasSufficientOverallEvidence: z.boolean(),
  overallReadinessPercent: z.number().nullable(),
  overallLabel: z.string(),
  strongTopics: z.array(z.string()),
  weakTopics: z.array(z.string()),
  unassessedTopics: z.array(z.string()),
  topics: z.array(
    z.object({
      topicId: z.string(),
      topicLabel: z.string(),
      status: z.string(),
      scorePercent: z.number().nullable(),
      evidenceCount: z.number(),
      distinctProblems: z.number(),
      independentExamCount: z.number(),
      assistedCount: z.number(),
      recurringMistakes: z.number(),
      recommendedAction: z.string(),
    }),
  ),
  independentExamSessions: z.number(),
  disclaimer: z.string(),
  recommendedActions: z.array(z.string()),
})
export type ExamReadiness = z.infer<typeof examReadinessSchema>

export const answerSheetSchema = z.object({
  id: z.string(),
  title: z.string(),
  status: z.string(),
  extractionSource: z.string(),
  totalSuggestedScore: z.number().nullable().optional(),
  totalApprovedScore: z.number().nullable().optional(),
  maxScore: z.number(),
  flags: z.array(z.string()),
  report: z.record(z.string(), z.unknown()),
  pages: z.array(
    z.object({
      id: z.number(),
      pageNumber: z.number(),
      mimeType: z.string(),
      byteSize: z.number(),
      widthPx: z.number(),
      heightPx: z.number(),
      extracted: z.record(z.string(), z.unknown()),
      corrected: z.record(z.string(), z.unknown()).nullable().optional(),
      flags: z.array(z.string()),
    }),
  ),
  createdAt: z.string(),
  updatedAt: z.string(),
})
export type AnswerSheet = z.infer<typeof answerSheetSchema>

export const copilotDraftSchema = z.object({
  id: z.string(),
  draftType: z.string(),
  title: z.string(),
  topicId: z.string(),
  gradeLevel: z.string(),
  classId: z.string().nullable().optional(),
  promptText: z.string(),
  content: z.record(z.string(), z.unknown()),
  provenance: z.string(),
  status: z.string(),
  createdAt: z.string(),
  updatedAt: z.string(),
})
export type CopilotDraft = z.infer<typeof copilotDraftSchema>

export const classroomIntelligenceSchema = z.object({
  classId: z.string(),
  className: z.string(),
  enrolledStudents: z.number(),
  smallGroupThreshold: z.number(),
  excludesPrivatePractice: z.boolean(),
  completionRatePercent: z.number().nullable(),
  cells: z.array(
    z.object({
      topicId: z.string(),
      topicLabel: z.string(),
      status: z.string(),
      observationCount: z.number(),
      distinctStudents: z.number(),
      correctCount: z.number(),
      incorrectCount: z.number(),
      accuracyPercent: z.number().nullable(),
      suppressed: z.boolean(),
      commonMistake: z.string().nullable().optional(),
    }),
  ),
  topMisconceptions: z.array(z.record(z.string(), z.unknown())),
  teachingPriorities: z.array(z.string()),
  disclaimer: z.string(),
})
export type ClassroomIntelligence = z.infer<typeof classroomIntelligenceSchema>

export const adaptiveAssignmentSchema = z.object({
  id: z.string(),
  classId: z.string(),
  title: z.string(),
  topicId: z.string(),
  learningObjective: z.string(),
  difficultyRange: z.string(),
  totalMarks: z.number(),
  status: z.string(),
  poolCount: z.number(),
  allocatedStudentCount: z.number(),
  tierBreakdown: z.record(z.string(), z.number()),
  createdAt: z.string(),
  publishedAt: z.string().nullable().optional(),
})
export type AdaptiveAssignment = z.infer<typeof adaptiveAssignmentSchema>

export const studentVariantSchema = z.object({
  assignmentId: z.string(),
  title: z.string(),
  topicId: z.string(),
  learningObjective: z.string(),
  variantTier: z.string(),
  allocationReason: z.string(),
  status: z.string(),
  totalMarks: z.number(),
  questions: z.array(z.record(z.string(), z.unknown())),
  assignedAt: z.string(),
})
export type StudentVariant = z.infer<typeof studentVariantSchema>

export const educationApi = {
  // Question Vault
  async listQuestions(signal?: AbortSignal): Promise<QuestionItem[]> {
    if (fixtureMode) return []
    return request(
      '/api/questions',
      'GET',
      z.array(questionItemSchema),
      undefined,
      signal,
    )
  },
  async generateQuestions(payload: {
    topicId: string
    difficulty: 'foundational' | 'standard' | 'challenge'
    count: number
    maxMarks: number
    prompt?: string
  }) {
    if (fixtureMode) {
      return {
        createdCount: 0,
        verifiedCount: 0,
        needsReviewCount: 0,
        rejectedCount: 0,
        duplicateSkippedCount: 0,
        source: 'fixture',
        questions: [],
        rejectedReasons: [],
      }
    }
    return request(
      '/api/questions/generate',
      'POST',
      questionGenResponseSchema,
      payload,
    )
  },
  async approveQuestion(id: string): Promise<QuestionItem> {
    return request(
      `/api/questions/${encodeURIComponent(id)}/approve`,
      'POST',
      questionItemSchema,
      {},
    )
  },
  async archiveQuestion(id: string): Promise<QuestionItem> {
    return request(
      `/api/questions/${encodeURIComponent(id)}/archive`,
      'POST',
      questionItemSchema,
      {},
    )
  },

  // Study Navigator
  async listStudyPlans(signal?: AbortSignal): Promise<StudyPlan[]> {
    if (fixtureMode) return []
    return request(
      '/api/study-plans',
      'GET',
      z.array(studyPlanSchema),
      undefined,
      signal,
    )
  },
  async createStudyPlan(payload: {
    title: string
    examDate: string
    dailyMinutes: number
    sessionMinutes: number
    topics: string[]
    language: Language
  }): Promise<StudyPlan> {
    return request('/api/study-plans', 'POST', studyPlanSchema, payload)
  },
  async updateStudyTask(
    planId: string,
    taskId: number,
    payload: { status?: string; scheduledDate?: string },
  ): Promise<StudyPlan> {
    return request(
      `/api/study-plans/${encodeURIComponent(planId)}/tasks/${taskId}`,
      'PATCH',
      studyPlanSchema,
      payload,
    )
  },
  async regenerateStudyPlan(planId: string): Promise<StudyPlan> {
    return request(
      `/api/study-plans/${encodeURIComponent(planId)}/regenerate`,
      'POST',
      studyPlanSchema,
      {},
    )
  },

  // Exam Studio & Smart Marking
  async listExams(signal?: AbortSignal): Promise<ExamDefinition[]> {
    if (fixtureMode) return []
    return request(
      '/api/exams',
      'GET',
      z.array(examDefinitionSchema),
      undefined,
      signal,
    )
  },
  async createExam(payload: {
    title: string
    topics: string[]
    difficulty: 'foundational' | 'standard' | 'challenge'
    mode: 'practice' | 'timed_mock' | 'published_assessment'
    durationMinutes: number
    questionCount: number
    questionIds?: string[]
    classId?: string | null
  }): Promise<ExamDefinition> {
    return request('/api/exams', 'POST', examDefinitionSchema, payload)
  },
  async publishExam(id: string): Promise<ExamDefinition> {
    return request(
      `/api/exams/${encodeURIComponent(id)}/publish`,
      'POST',
      examDefinitionSchema,
      {},
    )
  },
  async startExam(id: string): Promise<ExamSession> {
    return request(
      `/api/exams/${encodeURIComponent(id)}/start`,
      'POST',
      examSessionSchema,
      {},
    )
  },
  async listExamSessions(signal?: AbortSignal): Promise<ExamSession[]> {
    if (fixtureMode) return []
    return request(
      '/api/exam-sessions',
      'GET',
      z.array(examSessionSchema),
      undefined,
      signal,
    )
  },
  async saveExamResponse(
    sessionId: string,
    payload: { snapshotId: number; answerText: string; workingLines: string[] },
  ): Promise<ExamSession> {
    return request(
      `/api/exam-sessions/${encodeURIComponent(sessionId)}/responses`,
      'PUT',
      examSessionSchema,
      payload,
    )
  },
  async submitExam(sessionId: string, requestId: string): Promise<ExamSession> {
    return request(
      `/api/exam-sessions/${encodeURIComponent(sessionId)}/submit`,
      'POST',
      examSessionSchema,
      { requestId },
    )
  },

  // Exam Readiness
  async getReadiness(
    lang: Language,
    signal?: AbortSignal,
  ): Promise<ExamReadiness> {
    if (fixtureMode) {
      return {
        usesPersonalization: true,
        hasSufficientOverallEvidence: false,
        overallReadinessPercent: null,
        overallLabel: 'Insufficient syllabus coverage',
        strongTopics: [],
        weakTopics: [],
        unassessedTopics: [
          'Foundations & Transposition',
          'Linear Equations',
          'Quadratic Equations',
          'Trigonometry',
        ],
        topics: [
          {
            topicId: 'quadratic',
            topicLabel: 'Quadratic Equations',
            status: 'not_assessed',
            scorePercent: null,
            evidenceCount: 0,
            distinctProblems: 0,
            independentExamCount: 0,
            assistedCount: 0,
            recurringMistakes: 0,
            recommendedAction:
              'Complete 2–3 distinct verified problems in Quadratic Equations.',
          },
        ],
        independentExamSessions: 0,
        disclaimer:
          'Estimate based solely on verified practice and independent exam evidence — not a prediction of actual exam marks.',
        recommendedActions: [
          'Assess baseline readiness in Quadratic Equations.',
        ],
      }
    }
    return request(
      `/api/exam-readiness?language=${lang}`,
      'GET',
      examReadinessSchema,
      undefined,
      signal,
    )
  },

  // AnswerSheet AI
  async listAnswerSheets(signal?: AbortSignal): Promise<AnswerSheet[]> {
    if (fixtureMode) return []
    return request(
      '/api/answer-sheets',
      'GET',
      z.array(answerSheetSchema),
      undefined,
      signal,
    )
  },
  async uploadAnswerSheet(title: string, files: File[]): Promise<AnswerSheet> {
    const fd = new FormData()
    fd.append('title', title)
    for (const f of files) fd.append('files', f)
    const res = await fetch('/api/answer-sheets', {
      method: 'POST',
      credentials: 'include',
      body: fd,
    })
    if (!res.ok) {
      throw new Error(`Upload failed (HTTP ${res.status})`)
    }
    return answerSheetSchema.parse(await res.json())
  },
  async correctAnswerSheetPage(
    submissionId: string,
    pageNumber: number,
    extractedQuestions: Record<string, unknown>[],
    note: string,
  ): Promise<AnswerSheet> {
    return request(
      `/api/answer-sheets/${encodeURIComponent(submissionId)}/pages/${pageNumber}`,
      'PATCH',
      answerSheetSchema,
      { extractedQuestions, note },
    )
  },

  // AI Teacher Copilot
  async listCopilotDrafts(signal?: AbortSignal): Promise<CopilotDraft[]> {
    if (fixtureMode) return []
    return request(
      '/api/copilot/drafts',
      'GET',
      z.array(copilotDraftSchema),
      undefined,
      signal,
    )
  },
  async generateCopilotDraft(payload: {
    draftType: 'lesson_plan' | 'rubric' | 'activity' | 'homework' | 'exam_draft'
    prompt: string
    topicId: string
    gradeLevel: string
    durationMinutes: number
    language: Language
  }): Promise<CopilotDraft> {
    return request('/api/copilot/generate', 'POST', copilotDraftSchema, payload)
  },
  async approveCopilotDraft(id: string): Promise<CopilotDraft> {
    return request(
      `/api/copilot/drafts/${encodeURIComponent(id)}`,
      'PATCH',
      copilotDraftSchema,
      { status: 'approved' },
    )
  },

  // Classroom Intelligence
  async getClassroomIntelligence(
    classId: string,
    signal?: AbortSignal,
  ): Promise<ClassroomIntelligence> {
    if (fixtureMode) {
      return {
        classId,
        className: 'Class 10 Maths',
        enrolledStudents: 0,
        smallGroupThreshold: 3,
        excludesPrivatePractice: true,
        completionRatePercent: null,
        cells: [
          {
            topicId: 'quadratic',
            topicLabel: 'Quadratic Equations',
            status: 'no_evidence',
            observationCount: 0,
            distinctStudents: 0,
            correctCount: 0,
            incorrectCount: 0,
            accuracyPercent: null,
            suppressed: false,
            commonMistake: null,
          },
        ],
        topMisconceptions: [],
        teachingPriorities: [
          'Aggregate priorities will appear once at least 3 distinct students submit verified classwork.',
        ],
        disclaimer:
          'Small groups fewer than 3 distinct students are suppressed for privacy. Private practice is always excluded.',
      }
    }
    return request(
      `/api/classes/${encodeURIComponent(classId)}/intelligence`,
      'GET',
      classroomIntelligenceSchema,
      undefined,
      signal,
    )
  },

  // Adaptive Assignments
  async listAdaptiveAssignments(
    signal?: AbortSignal,
  ): Promise<AdaptiveAssignment[]> {
    if (fixtureMode) return []
    return request(
      '/api/adaptive-assignments',
      'GET',
      z.array(adaptiveAssignmentSchema),
      undefined,
      signal,
    )
  },
  async createAdaptiveAssignment(payload: {
    classId: string
    title: string
    topicId: string
    questionIds: string[]
  }): Promise<AdaptiveAssignment> {
    return request(
      '/api/adaptive-assignments',
      'POST',
      adaptiveAssignmentSchema,
      payload,
    )
  },
  async publishAdaptiveAssignment(
    id: string,
    requestId: string,
  ): Promise<AdaptiveAssignment> {
    return request(
      `/api/adaptive-assignments/${encodeURIComponent(id)}/publish`,
      'POST',
      adaptiveAssignmentSchema,
      { requestId },
    )
  },
  async listStudentVariants(signal?: AbortSignal): Promise<StudentVariant[]> {
    if (fixtureMode) return []
    return request(
      '/api/student/adaptive-assignments',
      'GET',
      z.array(studentVariantSchema),
      undefined,
      signal,
    )
  },
}
