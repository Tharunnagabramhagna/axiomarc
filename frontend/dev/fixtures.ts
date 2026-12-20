import { createSchool } from './school.ts'
import { createStudy } from './study.ts'
import { randomUUID } from 'node:crypto'
import type { Plugin } from 'vite'
import type { Account } from '../src/services/api/session'
import { z } from 'zod'

const credentials = z.object({
  email: z.enum(['student@example.test', 'teacher@example.test']),
  password: z.literal('learn-demo'),
})
const language = z.object({ language: z.enum(['en', 'hi']) })
type Role = Account['role']

export function fixtures(): Plugin {
  const school = createSchool()
  const study = createStudy(school.question)
  const sessions = new Map<string, { role: Role; expires: number }>()
  const accounts: Record<Role, Account> = {
    student: {
      id: 'fixture-student',
      name: 'Aarav Shah',
      role: 'student',
      language: null,
      email: 'student@example.test',
      emailVerified: true,
      twoStepEnabled: false,
      hasPassword: true,
      theme: 'system',
      reducedMotion: false,
      avatarUrl: null,
      linkedProviders: [],
    },
    teacher: {
      id: 'fixture-teacher',
      name: 'Meera Rao',
      role: 'teacher',
      language: null,
      email: 'teacher@example.test',
      emailVerified: true,
      twoStepEnabled: false,
      hasPassword: true,
      theme: 'system',
      reducedMotion: false,
      avatarUrl: null,
      linkedProviders: [],
    },
  }
  return {
    name: 'local-scenarios',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/__fixtures', async (req, res) => {
        const send = (status: number, value: unknown = null) => {
          res.writeHead(status, {
            'Content-Type': 'application/json',
            'Cache-Control': 'no-store',
          })
          res.end(JSON.stringify(value))
        }
        if (req.headers['sec-fetch-site'] !== 'same-origin') return send(403)
        const key =
          req.headers.cookie?.match(/(?:^|; )arc_demo=([^;]+)/)?.[1] ?? ''
        const route = req.method + ' ' + req.url
        try {
          const chunks: Buffer[] = []
          let size = 0
          for await (const chunk of req) {
            size += chunk.length
            if (size > 9 * 1024 * 1024) return send(413)
            chunks.push(chunk)
          }
          const bytes = Buffer.concat(chunks)
          const input: unknown =
            bytes.length &&
            req.headers['content-type']?.startsWith('application/json')
              ? JSON.parse(bytes.toString())
              : null
          await new Promise((resolve) => setTimeout(resolve, 220))
          if (route === 'POST /login') {
            const result = credentials.safeParse(input)
            if (!result.success) return send(401)
            const role =
              result.data.email === 'student@example.test'
                ? 'student'
                : 'teacher'
            const id = randomUUID()
            sessions.delete(key)
            sessions.set(id, { role, expires: Date.now() + 3600000 })
            res.setHeader(
              'Set-Cookie',
              'arc_demo=' +
                id +
                '; HttpOnly; SameSite=Strict; Path=/__fixtures',
            )
            return send(200, accounts[role])
          }
          if (route === 'POST /logout') {
            sessions.delete(key)
            res.setHeader(
              'Set-Cookie',
              'arc_demo=; HttpOnly; SameSite=Strict; Path=/__fixtures; Max-Age=0',
            )
            return send(204)
          }
          const active = sessions.get(key)
          if (!active || active.expires <= Date.now()) return send(401)
          const user = accounts[active.role]
          if (route === 'GET /me') return send(200, user)
          if (route === 'PATCH /preferences') {
            user.language = language.parse(input).language
            return send(200, user)
          }
          if (
            [
              'GET /school',
              'POST /join',
              'POST /create',
              'POST /updateClass',
              'POST /regenerateCode',
              'POST /roster',
              'POST /draft',
              'POST /publish',
              'POST /insights',
            ].includes(route)
          )
            return school.handle(route, input, user.role === 'teacher', send)
          if (user.role === 'student') return study(route, input, bytes, send)
          send(403)
        } catch {
          send(400)
        }
      })
    },
  }
}
