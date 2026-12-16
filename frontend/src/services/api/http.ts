import type { ZodType } from 'zod'

export class ApiError extends Error {
  constructor(
    public code:
      | 'offline'
      | 'timeout'
      | 'invalid'
      | 'expired'
      | 'denied'
      | 'unavailable'
      | 'credentials'
      | 'unreadable'
      | 'code'
      | 'conflict'
      | 'duplicate'
      | 'failed',
    public status = 0,
  ) {
    super(code)
  }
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
  method: 'GET' | 'POST' | 'PATCH',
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
      if (status === 401 && !login)
        window.dispatchEvent(new Event('session-expired'))
      const code =
        status === 401
          ? login
            ? 'credentials'
            : 'expired'
          : status === 403
            ? 'denied'
            : status === 409
              ? path.endsWith('/register')
                ? 'duplicate'
                : 'conflict'
              : status === 422 && path.endsWith('/extract')
                ? 'unreadable'
                : status === 404 && path.endsWith('/join')
                  ? 'code'
                  : status === 404 || status === 501
                    ? 'unavailable'
                    : 'failed'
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
