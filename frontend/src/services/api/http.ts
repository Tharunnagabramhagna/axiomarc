import type { ZodType } from 'zod'

export type ApiErrorCode =
  | 'offline'
  | 'timeout'
  | 'invalid'
  | 'expired'
  | 'denied'
  | 'role_forbidden'
  | 'answer_locked'
  | 'already_enrolled'
  | 'classroom_full'
  | 'enrollment_paused'
  | 'capacity_below_enrollment'
  | 'rate_limited'
  | 'unavailable'
  | 'credentials'
  | 'unreadable'
  | 'code'
  | 'conflict'
  | 'request_conflict'
  | 'duplicate'
  | 'invalid_otp'
  | 'challenge_expired'
  | 'otp_max_attempts'
  | 'resend_cooldown'
  | 'email_unavailable'
  | 'recent_auth_required'
  | 'cannot_unlink_last_auth'
  | 'current_password_required'
  | 'same_password'
  | 'oauth_not_configured'
  | 'failed'

export class ApiError extends Error {
  constructor(
    public code: ApiErrorCode,
    public status = 0,
  ) {
    super(code)
  }
}

function mapErrorCode(
  status: number,
  path: string,
  serverCode?: string,
): ApiErrorCode {
  if (serverCode === 'CLASS_CODE_NOT_FOUND') return 'code'
  if (serverCode === 'ALREADY_ENROLLED') return 'already_enrolled'
  if (serverCode === 'CLASSROOM_FULL') return 'classroom_full'
  if (serverCode === 'ENROLLMENT_PAUSED') return 'enrollment_paused'
  if (serverCode === 'CAPACITY_BELOW_ENROLLMENT')
    return 'capacity_below_enrollment'
  if (serverCode === 'RATE_LIMITED' || status === 429) return 'rate_limited'
  if (serverCode === 'ROLE_FORBIDDEN') return 'role_forbidden'
  if (serverCode === 'ANSWER_LOCKED') return 'answer_locked'
  if (serverCode === 'REQUEST_ID_CONFLICT') return 'request_conflict'
  if (serverCode === 'EMAIL_EXISTS') return 'duplicate'
  if (serverCode === 'SESSION_EXPIRED' || serverCode === 'UNAUTHORIZED') {
    return path.endsWith('/login') ? 'credentials' : 'expired'
  }
  if (serverCode === 'INVALID_CREDENTIALS') return 'credentials'
  if (serverCode === 'INVALID_OTP') return 'invalid_otp'
  if (serverCode === 'CHALLENGE_EXPIRED' || serverCode === 'CHALLENGE_INVALID')
    return 'challenge_expired'
  if (serverCode === 'OTP_MAX_ATTEMPTS') return 'otp_max_attempts'
  if (serverCode === 'RESEND_COOLDOWN') return 'resend_cooldown'
  if (serverCode === 'EMAIL_DELIVERY_UNAVAILABLE') return 'email_unavailable'
  if (serverCode === 'RECENT_AUTH_REQUIRED') return 'recent_auth_required'
  if (serverCode === 'CANNOT_UNLINK_LAST_AUTH') return 'cannot_unlink_last_auth'
  if (serverCode === 'CURRENT_PASSWORD_REQUIRED')
    return 'current_password_required'
  if (serverCode === 'SAME_PASSWORD') return 'same_password'
  if (serverCode === 'OAUTH_NOT_CONFIGURED') return 'oauth_not_configured'
  if (
    serverCode === 'VERSION_CONFLICT' ||
    serverCode === 'ATTEMPT_ALREADY_SUBMITTED'
  ) {
    return 'conflict'
  }

  const login = path.endsWith('/login')
  if (status === 401) return login ? 'credentials' : 'expired'
  if (status === 403)
    return path.includes('/reveal') ? 'answer_locked' : 'denied'
  if (status === 409)
    return path.endsWith('/register') ? 'duplicate' : 'conflict'
  if (status === 422 && path.endsWith('/extract')) return 'unreadable'
  if (status === 404 && path.endsWith('/join')) return 'code'
  if (status === 404 || status === 501) return 'unavailable'
  return 'failed'
}

export const fixtureMode =
  import.meta.env.DEV && import.meta.env.MODE === 'fixtures'

export function randomId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 0x0f) | 0x40
  bytes[8] = (bytes[8]! & 0x3f) | 0x80
  const hex = [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

export async function request<T>(
  path: string,
  method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE',
  schema: ZodType<T>,
  body?: unknown,
  signal?: AbortSignal,
  timeoutMs = 15000,
): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs)
  const form = body instanceof FormData
  try {
    const response = await fetch(path, {
      method,
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      ...(body === undefined
        ? {}
        : form
          ? { body }
          : {
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(body),
            }),
    })
    if (!response.ok) {
      const status = response.status
      const login = path.endsWith('/login')
      let serverCode: string | undefined
      try {
        const body = (await response.json()) as {
          error?: { code?: unknown }
        }
        if (body && typeof body.error?.code === 'string') {
          serverCode = body.error.code
        }
      } catch {
        /* ignore non-JSON error responses */
      }
      if (status === 401 && !login)
        window.dispatchEvent(new Event('session-expired'))
      if (serverCode === 'ROLE_FORBIDDEN')
        window.dispatchEvent(new Event('session-role-changed'))
      const code = mapErrorCode(status, path, serverCode)
      throw new ApiError(code, status)
    }
    const parsed = schema.safeParse(
      response.status === 204 ? undefined : await response.json(),
    )
    if (!parsed.success) throw new ApiError('invalid')
    return parsed.data
  } catch (error) {
    if (signal?.aborted || error instanceof ApiError) throw error
    throw new ApiError(
      timeout.aborted
        ? 'timeout'
        : error instanceof SyntaxError
          ? 'invalid'
          : 'offline',
    )
  }
}
