import { z } from 'zod'

// Classroom view models shared with the synthetic development service.
export const classroom = z.object({
  id: z.string(),
  name: z.string().trim().min(1),
  code: z.string().nullish(),
  studentCount: z.number().int().nonnegative().nullish(),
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
export type Assignment = z.infer<typeof assignment>
export type School = z.infer<typeof snapshot>
