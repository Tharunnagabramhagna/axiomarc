import { z } from 'zod'
import { fixtureMode, request } from './http'
import type { Language } from './session'

export const conversationItemSchema = z.object({
  id: z.string(),
  title: z.string(),
  folder: z.string(),
  topic: z.string().nullable().optional(),
  language: z.string(),
  isPinned: z.boolean(),
  isArchived: z.boolean(),
  messageCount: z.number(),
  createdAt: z.string(),
  updatedAt: z.string(),
})
export type ConversationItem = z.infer<typeof conversationItemSchema>

export const noteEntrySchema = z.object({
  id: z.string(),
  notebookName: z.string(),
  topicId: z.string(),
  title: z.string(),
  contentText: z.string(),
  formulaText: z.string(),
  sourceType: z.string(),
  sourceRef: z.string().nullable().optional(),
  provenance: z.string(),
  isBookmarked: z.boolean(),
  isArchived: z.boolean(),
  createdAt: z.string(),
  updatedAt: z.string(),
})
export type NoteEntry = z.infer<typeof noteEntrySchema>

export const formulaItemSchema = z.object({
  id: z.string(),
  subject: z.enum(['maths', 'physics']),
  topicId: z.string(),
  gradeLevel: z.string(),
  conceptId: z.string(),
  name: z.string(),
  expression: z.string(),
  variables: z.record(z.string(), z.string()),
  units: z.string(),
  conditions: z.string(),
  domainNote: z.string(),
  explanation: z.string(),
  example: z.string(),
  provenance: z.enum(['curated_standard', 'sympy_checked']),
  isFavorite: z.boolean(),
})
export type FormulaItem = z.infer<typeof formulaItemSchema>

export const focusSessionSchema = z.object({
  id: z.string(),
  label: z.string(),
  durationMinutes: z.number(),
  breakMinutes: z.number(),
  status: z.string(),
  startedAt: z.string(),
  endsAt: z.string(),
  remainingSeconds: z.number(),
  completedAt: z.string().nullable().optional(),
})
export type FocusSession = z.infer<typeof focusSessionSchema>

export const notificationListSchema = z.object({
  unreadCount: z.number(),
  items: z.array(
    z.object({
      id: z.string(),
      category: z.string(),
      title: z.string(),
      body: z.string(),
      linkPath: z.string(),
      isRead: z.boolean(),
      readAt: z.string().nullable().optional(),
      createdAt: z.string(),
    }),
  ),
})
export type NotificationList = z.infer<typeof notificationListSchema>

export const achievementSchema = z.object({
  id: z.string(),
  title: z.string(),
  description: z.string(),
  rule: z.string(),
  unlocked: z.boolean(),
  progressCurrent: z.number(),
  progressTarget: z.number(),
  evidenceNote: z.string().nullable().optional(),
  awardedAt: z.string().nullable().optional(),
})
export type AchievementItem = z.infer<typeof achievementSchema>

const FIXTURE_FORMULAS: FormulaItem[] = [
  {
    id: 'quadratic_formula',
    subject: 'maths',
    topicId: 'quadratic',
    gradeLevel: 'Class 10',
    conceptId: 'quadratic_formula',
    name: 'Quadratic Formula',
    expression: 'x = (-b ± √(b² - 4ac)) / (2a)',
    variables: { a: 'x² coeff (a ≠ 0)', b: 'x coeff', c: 'constant' },
    units: 'dimensionless',
    conditions: 'ax² + bx + c = 0, a ≠ 0',
    domainNote: 'Real roots when b² - 4ac ≥ 0.',
    explanation: 'Exact roots for any quadratic equation.',
    example: 'x² - 5x + 6 = 0 → x = 2 or x = 3.',
    provenance: 'sympy_checked',
    isFavorite: false,
  },
  {
    id: 'kinetic_energy',
    subject: 'physics',
    topicId: 'mechanics',
    gradeLevel: 'Class 9–11',
    conceptId: 'arithmetic_operations',
    name: 'Translational Kinetic Energy',
    expression: 'KE = ½ m v²',
    variables: { KE: 'energy (J)', m: 'mass (kg)', v: 'speed (m/s)' },
    units: 'J',
    conditions: 'Non-relativistic speeds',
    domainNote: 'm > 0, KE ≥ 0.',
    explanation: 'Energy due to linear motion.',
    example: 'm = 2 kg, v = 4 m/s → KE = 16 J.',
    provenance: 'curated_standard',
    isFavorite: false,
  },
]

export const premiumApi = {
  // Chat Studio
  async listConversations(
    search = '',
    signal?: AbortSignal,
  ): Promise<ConversationItem[]> {
    if (fixtureMode) return []
    const q = search.trim()
      ? `?search=${encodeURIComponent(search.trim())}`
      : ''
    return request(
      `/api/chat/conversations${q}`,
      'GET',
      z.array(conversationItemSchema),
      undefined,
      signal,
    )
  },
  async updateConversation(
    id: string,
    payload: {
      title?: string
      folder?: string
      isPinned?: boolean
      isArchived?: boolean
    },
  ): Promise<ConversationItem> {
    return request(
      `/api/chat/conversations/${encodeURIComponent(id)}`,
      'PATCH',
      conversationItemSchema,
      payload,
    )
  },
  async deleteConversation(id: string): Promise<void> {
    await fetch(`/api/chat/conversations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      credentials: 'include',
    })
  },

  // ArcNotes
  async listNotes(search = '', signal?: AbortSignal): Promise<NoteEntry[]> {
    if (fixtureMode) return []
    const q = search.trim()
      ? `?search=${encodeURIComponent(search.trim())}`
      : ''
    return request(
      `/api/notes${q}`,
      'GET',
      z.array(noteEntrySchema),
      undefined,
      signal,
    )
  },
  async createNote(payload: {
    notebookName?: string
    topicId?: string
    title: string
    contentText: string
    formulaText?: string
    sourceType?:
      | 'user_note'
      | 'ai_explanation'
      | 'formula'
      | 'verified_solution'
      | 'mistake_fix'
    provenance?: string
  }): Promise<NoteEntry> {
    return request('/api/notes', 'POST', noteEntrySchema, payload)
  },
  async toggleBookmark(id: string, isBookmarked: boolean): Promise<NoteEntry> {
    return request(
      `/api/notes/${encodeURIComponent(id)}`,
      'PATCH',
      noteEntrySchema,
      { isBookmarked },
    )
  },
  async deleteNote(id: string): Promise<void> {
    await fetch(`/api/notes/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      credentials: 'include',
    })
  },

  // Formula Vault
  async listFormulas(
    search = '',
    signal?: AbortSignal,
  ): Promise<FormulaItem[]> {
    if (fixtureMode) {
      const q = search.trim().toLowerCase()
      return FIXTURE_FORMULAS.filter(
        (f) => !q || f.name.toLowerCase().includes(q),
      )
    }
    const q = search.trim()
      ? `?search=${encodeURIComponent(search.trim())}`
      : ''
    return request(
      `/api/formulas${q}`,
      'GET',
      z.array(formulaItemSchema),
      undefined,
      signal,
    )
  },
  async toggleFavorite(id: string): Promise<{ isFavorite: boolean }> {
    if (fixtureMode) return { isFavorite: true }
    return request(
      `/api/formulas/${encodeURIComponent(id)}/favorite`,
      'POST',
      z.object({ formulaId: z.string(), isFavorite: z.boolean() }),
      {},
    )
  },

  // Focus Studio
  async getFocus(signal?: AbortSignal): Promise<FocusSession | null> {
    if (fixtureMode) return null
    return request(
      '/api/focus',
      'GET',
      focusSessionSchema.nullable(),
      undefined,
      signal,
    )
  },
  async startFocus(payload: {
    label: string
    durationMinutes: number
    breakMinutes: number
  }): Promise<FocusSession> {
    return request('/api/focus/start', 'POST', focusSessionSchema, payload)
  },
  async transitionFocus(
    id: string,
    action: 'pause' | 'resume' | 'complete' | 'stop',
  ): Promise<FocusSession> {
    return request(
      `/api/focus/${encodeURIComponent(id)}/${action}`,
      'POST',
      focusSessionSchema,
      {},
    )
  },

  // ArcConnect
  async listNotifications(signal?: AbortSignal): Promise<NotificationList> {
    if (fixtureMode) return { unreadCount: 0, items: [] }
    return request(
      '/api/notifications',
      'GET',
      notificationListSchema,
      undefined,
      signal,
    )
  },
  async markAllRead(): Promise<void> {
    if (fixtureMode) return
    await request(
      '/api/notifications/read-all',
      'POST',
      z.object({ markedRead: z.number() }),
      {},
    )
  },

  // ArcAchievements
  async listAchievements(signal?: AbortSignal): Promise<AchievementItem[]> {
    if (fixtureMode) {
      return [
        {
          id: 'first_step',
          title: 'First Step',
          description: 'Complete your first SymPy-verified problem.',
          rule: '1 distinct verified complete problem',
          unlocked: false,
          progressCurrent: 0,
          progressTarget: 1,
        },
      ]
    }
    return request(
      '/api/achievements',
      'GET',
      z.array(achievementSchema),
      undefined,
      signal,
    )
  },

  // ArcShare
  async exportPdf(payload: {
    title: string
    bodyLines: string[]
    formula?: string
    provenanceLabel?: string
    language: Language
  }): Promise<Blob> {
    const res = await fetch('/api/share/export-pdf', {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Export failed (HTTP ${res.status})`)
    return res.blob()
  },
  async createShareLink(payload: {
    exportType: 'explanation' | 'note' | 'formula' | 'study_plan' | 'readiness'
    title: string
    content: Record<string, unknown>
    provenance?: string
    expiresHours?: number
  }): Promise<{ id: string; token: string }> {
    return request(
      '/api/share/links',
      'POST',
      z.object({ id: z.string(), token: z.string() }),
      payload,
    )
  },
}
