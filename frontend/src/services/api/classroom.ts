import { z } from 'zod'
import { fixtureMode, request } from './http'
import { scenario } from './study'
import {
  assignment,
  classRoster,
  classroom,
  insights,
  snapshot,
  type Assignment,
} from './school'

const liveInsightsResponse = z.object({
  classId: z.string(),
  assignmentId: z.string().nullable().optional(),
  counts: z.array(
    z.object({
      category: z.string().min(1),
      categoryLabel: z.string().nullable().optional(),
      studentCount: z.number().int().nonnegative(),
      suppressed: z.boolean(),
    }),
  ),
})

export type CreateClassInput =
  | string
  | {
      name: string
      maxStudents?: number
      enrollmentOpen?: boolean
      requestId?: string
    }

export const classroomApi = {
  list: (signal: AbortSignal) =>
    fixtureMode
      ? scenario('school', snapshot, undefined, signal)
      : request('/api/classes', 'GET', snapshot, undefined, signal),
  create: async (input: CreateClassInput) => {
    const payload = typeof input === 'string' ? { name: input } : input
    if (fixtureMode) return scenario('create', z.string(), payload)
    const created = await request('/api/classes', 'POST', classroom, payload)
    return created.id
  },
  update: (
    classId: string,
    payload: { maxStudents?: number; enrollmentOpen?: boolean },
  ) =>
    fixtureMode
      ? scenario('updateClass', classroom, { classId, ...payload })
      : request(
          '/api/classes/' + encodeURIComponent(classId),
          'PATCH',
          classroom,
          payload,
        ),
  regenerateCode: (classId: string) =>
    fixtureMode
      ? scenario('regenerateCode', classroom, { classId, confirm: true })
      : request(
          '/api/classes/' + encodeURIComponent(classId) + '/regenerate-code',
          'POST',
          classroom,
          { confirm: true },
        ),
  roster: (
    classId: string,
    page: number,
    pageSize: number,
    signal?: AbortSignal,
    search?: string,
  ) => {
    const cleaned = search?.trim() ?? ''
    if (fixtureMode) {
      return scenario(
        'roster',
        classRoster,
        { classId, page, pageSize, ...(cleaned ? { q: cleaned } : {}) },
        signal,
      )
    }
    const qs = new URLSearchParams({
      page: String(page),
      pageSize: String(pageSize),
    })
    if (cleaned) qs.set('q', cleaned)
    return request(
      '/api/classes/' + encodeURIComponent(classId) + `/students?${qs}`,
      'GET',
      classRoster,
      undefined,
      signal,
    )
  },
  join: async (code: string) => {
    if (fixtureMode) return scenario('join', z.string(), { code })
    const joined = await request('/api/classes/join', 'POST', classroom, {
      code,
    })
    return joined.id
  },
  save: (draft: Assignment) =>
    fixtureMode
      ? scenario('draft', assignment, draft)
      : request('/api/assignments/draft', 'POST', assignment, draft),
  publish: ({ id, version }: Assignment) =>
    fixtureMode
      ? scenario('publish', assignment, { id, version })
      : request(
          '/api/assignments/' + encodeURIComponent(id) + '/publish',
          'POST',
          assignment,
          { version },
        ),
  insights: async (
    room: string,
    filter: string,
    signal: AbortSignal,
    language: 'en' | 'hi' = 'en',
  ) => {
    if (fixtureMode)
      return scenario('insights', insights, { room, filter }, signal)
    const params = new URLSearchParams({ language })
    if (filter) params.set('assignmentId', filter)
    const raw = await request(
      '/api/classes/' +
        encodeURIComponent(room) +
        '/insights?' +
        params.toString(),
      'GET',
      liveInsightsResponse,
      undefined,
      signal,
    )
    return raw.counts.map((item) => ({
      label: item.category,
      categoryLabel: item.categoryLabel ?? null,
      count: item.suppressed ? null : item.studentCount,
    }))
  },
}
