import { z } from 'zod'

export const CLASS_CAPACITIES = [
  100, 200, 300, 400, 500, 600, 700, 800, 900, 1000,
] as const

export const enrollmentStatusSchema = z.enum(['open', 'paused', 'full'])

// Classroom view models shared with the synthetic development service.
export const classroom = z.object({
  id: z.string(),
  name: z.string().trim().min(1),
  code: z.string().nullish(),
  maxStudents: z.number().int().min(100).max(1000).default(100),
  studentCount: z.number().int().nonnegative().nullish(),
  remainingSeats: z.number().int().nonnegative().nullish(),
  enrollmentOpen: z.boolean().default(true),
  enrollmentStatus: enrollmentStatusSchema.default('open'),
})
export const rosterStudent = z.object({
  id: z.string(),
  name: z.string(),
  email: z.string(),
  joinedAt: z.string().nullish(),
})
export const classRoster = z.object({
  classId: z.string(),
  name: z.string(),
  code: z.string(),
  maxStudents: z.number().int().min(100).max(1000),
  studentCount: z.number().int().nonnegative(),
  remainingSeats: z.number().int().nonnegative(),
  enrollmentOpen: z.boolean(),
  enrollmentStatus: enrollmentStatusSchema,
  page: z.number().int().min(1),
  pageSize: z.number().int().min(1).max(100),
  total: z.number().int().nonnegative(),
  items: rosterStudent.array(),
})
export const assignment = z.object({
  id: z.string(),
  classId: z.string(),
  title: z.string().trim().min(1),
  questions: z.array(z.string().trim().min(1)).min(1),
  published: z.boolean(),
  version: z.number().int(),
})
export const snapshot = z.object({
  rooms: classroom.array(),
  assignments: assignment.array(),
})
export const insights = z.array(
  z.object({
    label: z.string().min(1),
    categoryLabel: z.string().nullable().optional(),
    count: z.number().int().nonnegative().nullable(),
  }),
)
export type Classroom = z.infer<typeof classroom>
export type ClassRoster = z.infer<typeof classRoster>
export type Assignment = z.infer<typeof assignment>
export type School = z.infer<typeof snapshot>
