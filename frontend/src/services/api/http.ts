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
      | 'failed',
    public status = 0,
  ) {
    super(code)
  }
}

export const fixtureMode =
  import.meta.env.DEV && import.meta.env.MODE === 'fixtures'

export async function request<T>(
  path: string,
  method: 'GET' | 'POST' | 'PATCH',
  schema: ZodType<T>,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const timeout = AbortSignal.timeout(15000)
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
              ? 'conflict'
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
