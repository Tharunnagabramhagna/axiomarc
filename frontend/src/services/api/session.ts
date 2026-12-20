import { z } from 'zod'
import { ApiError, fixtureMode, request } from './http'

export type Language = 'en' | 'hi'
export type ThemePreference = 'system' | 'light' | 'dark'
export type OAuthProvider = 'google' | 'facebook'

const account = z.object({
  id: z.string().optional().default(''),
  role: z.enum(['student', 'teacher']),
  name: z.string().min(1),
  language: z.enum(['en', 'hi']).nullable(),
  email: z.string().optional().default(''),
  emailVerified: z.boolean().optional().default(false),
  twoStepEnabled: z.boolean().optional().default(false),
  hasPassword: z.boolean().optional().default(true),
  theme: z.enum(['system', 'light', 'dark']).optional().default('system'),
  reducedMotion: z.boolean().optional().default(false),
  avatarUrl: z.string().nullable().optional().default(null),
  linkedProviders: z
    .array(z.enum(['google', 'facebook']))
    .optional()
    .default([]),
})
export type Account = z.infer<typeof account>

const twoStepChallenge = z.object({
  requiresTwoStep: z.literal(true),
  maskedEmail: z.string(),
  expiresInSeconds: z.number().int(),
  resendCooldownSeconds: z.number().int(),
})
export type TwoStepChallenge = z.infer<typeof twoStepChallenge>

const loginOutcome = z.union([account, twoStepChallenge])
export type LoginOutcome = z.infer<typeof loginOutcome>

const authProvidersSchema = z.object({
  google: z.boolean(),
  facebook: z.boolean(),
  emailDelivery: z.boolean(),
})
export type AuthProviders = z.infer<typeof authProvidersSchema>

const toggleStartSchema = z.object({
  challengeId: z.string(),
  maskedEmail: z.string(),
  expiresInSeconds: z.number().int(),
  resendCooldownSeconds: z.number().int(),
})
export type TwoStepToggleStart = z.infer<typeof toggleStartSchema>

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

export async function getAuthProviders(
  signal?: AbortSignal,
): Promise<AuthProviders> {
  if (fixtureMode) {
    return { google: false, facebook: false, emailDelivery: false }
  }
  try {
    return await request(
      '/api/auth/providers',
      'GET',
      authProvidersSchema,
      undefined,
      signal,
    )
  } catch {
    return { google: false, facebook: false, emailDelivery: false }
  }
}

export async function login(
  email: string,
  password: string,
): Promise<LoginOutcome> {
  if (fixtureMode)
    return request('/__fixtures/login', 'POST', account, { email, password })
  return request('/api/auth/login', 'POST', loginOutcome, { email, password })
}

export async function verifyLoginTwoStep(code: string): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/auth/2fa/verify', 'POST', account, { code })
}

export async function resendLoginTwoStep(): Promise<TwoStepChallenge> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/auth/2fa/resend', 'POST', twoStepChallenge, {})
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

export async function updateProfile(payload: {
  language?: Language
  name?: string
  theme?: ThemePreference
  reducedMotion?: boolean
}): Promise<Account> {
  if (fixtureMode) {
    if (payload.language) {
      return request('/__fixtures/preferences', 'PATCH', account, {
        language: payload.language,
      })
    }
    throw new ApiError('unavailable')
  }
  return request('/api/me', 'PATCH', account, payload)
}

export async function uploadAvatar(file: File): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  const form = new FormData()
  form.append('file', file)
  return request('/api/me/avatar', 'PUT', account, form)
}

export async function deleteAvatar(): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/me/avatar', 'DELETE', account)
}

export async function changePassword(payload: {
  currentPassword?: string
  newPassword: string
  revokeOtherSessions?: boolean
}): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/me/password', 'POST', account, payload)
}

export async function startEnableTwoStep(
  currentPassword?: string,
): Promise<TwoStepToggleStart> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request(
    '/api/me/security/2fa/enable/start',
    'POST',
    toggleStartSchema,
    currentPassword !== undefined ? { currentPassword } : {},
  )
}

export async function confirmEnableTwoStep(
  challengeId: string,
  code: string,
): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/me/security/2fa/enable/confirm', 'POST', account, {
    challengeId,
    code,
  })
}

export async function startDisableTwoStep(
  currentPassword?: string,
): Promise<TwoStepToggleStart> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request(
    '/api/me/security/2fa/disable/start',
    'POST',
    toggleStartSchema,
    currentPassword !== undefined ? { currentPassword } : {},
  )
}

export async function confirmDisableTwoStep(
  challengeId: string,
  code: string,
): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/me/security/2fa/disable/confirm', 'POST', account, {
    challengeId,
    code,
  })
}

export async function resendSettingsTwoStep(
  challengeId: string,
): Promise<TwoStepToggleStart> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request('/api/me/security/2fa/resend', 'POST', toggleStartSchema, {
    challengeId,
  })
}

export async function unlinkOAuthProvider(
  provider: OAuthProvider,
): Promise<Account> {
  if (fixtureMode) throw new ApiError('unavailable')
  return request(`/api/me/oauth/${provider}`, 'DELETE', account)
}

export function logout() {
  return request(
    fixtureMode ? '/__fixtures/logout' : '/api/auth/logout',
    'POST',
    z.unknown(),
  )
}
