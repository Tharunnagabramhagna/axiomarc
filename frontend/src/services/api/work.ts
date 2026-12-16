import { z } from 'zod'
// UI view models. Only the check request and incorrect example have a documented wire shape.
export const work = z.object({
  problem: z.string(),
  lines: z.array(z.string()).min(1),
  task: z.string().nullable(),
})
export const attempt = work.extend({
  id: z.string(),
  version: z.number().int(),
  submitted: z.boolean(),
})
export type Work = z.infer<typeof work>
export type Attempt = z.infer<typeof attempt>
