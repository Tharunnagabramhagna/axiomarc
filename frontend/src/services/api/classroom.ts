import { z } from 'zod'
import { scenario } from './study'
import { assignment, insights, snapshot, type Assignment } from './school'

export const classroomApi = {
  list: (signal: AbortSignal) =>
    scenario('school', snapshot, undefined, signal),
  create: (name: string) => scenario('create', z.string(), { name }),
  join: (code: string) => scenario('join', z.string(), { code }),
  save: (draft: Assignment) => scenario('draft', assignment, draft),
  publish: ({ id, version }: Assignment) =>
    scenario('publish', assignment, { id, version }),
  insights: (room: string, filter: string, signal: AbortSignal) =>
    scenario('insights', insights, { room, filter }, signal),
}
