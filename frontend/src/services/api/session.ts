import { z } from 'zod'
import { ApiError, fixtureMode, request } from './http'

export type Language = 'en' | 'hi'
const account = z.object({
  role: z.enum(['student', 'teacher']),
  name: z.string().min(1),
  language: z.enum(['en', 'hi']).nullable(),
})
export type Account = z.infer<typeof account>
export async function session(signal: AbortSignal) {
  try {
    if (fixtureMode)
      return await request('/__fixtures/me', 'GET', account, undefined, signal)
    return await request('/api/me', 'GET', account, undefined, signal)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}
export async function login(email: string, password: string): Promise<Account> {
  if (fixtureMode)
    return request('/__fixtures/login', 'POST', account, { email, password })
  return request('/api/auth/login', 'POST', account, { email, password })
}
export async function register(
  name: string,
  email: string,
  password: string,
  role: 'student' | 'teacher',
): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/auth/register', 'POST', account, {
    name,
    email,
    password,
    role,
  })
}
export async function setLanguage(language: Language): Promise<Account> {
  if (fixtureMode)
    return request('/__fixtures/preferences', 'PATCH', account, { language })
  return request('/api/me', 'PATCH', account, { language })
}
export function logout() {
  return request(
    fixtureMode ? '/__fixtures/logout' : '/api/auth/logout',
    'POST',
    z.unknown(),
  )
}
