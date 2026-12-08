// Thin fetch wrapper for the FastAPI backend (same origin; session cookie + CSRF header on mutations).
// Error envelope: {error: {code, message, field_errors?}, request_id}.

export class ApiError extends Error {
  status: number
  code: string
  fieldErrors?: Record<string, string>
  requestId?: string
  constructor(status: number, code: string, message: string, fieldErrors?: Record<string, string>, requestId?: string) {
    super(message)
    this.status = status
    this.code = code
    this.fieldErrors = fieldErrors
    this.requestId = requestId
  }
}

function csrfToken(): string | undefined {
  return document.cookie.split('; ').find((c) => c.startsWith('dr_csrf='))?.split('=')[1]
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (method !== 'GET' && method !== 'HEAD') {
    const token = csrfToken()
    if (token) headers.set('X-CSRF-Token', decodeURIComponent(token))
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let res: Response
  try {
    res = await fetch(path, { ...init, headers, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'network', 'The screening server could not be reached. Check that it is running, then try again.')
  }
  if (res.status === 204) return undefined as T
  const type = res.headers.get('content-type') ?? ''
  const body = type.includes('json') ? await res.json().catch(() => null) : null
  if (!res.ok) {
    const e = body?.error
    throw new ApiError(res.status, e?.code ?? 'http_' + res.status, e?.message ?? `Request failed (${res.status})`, e?.field_errors, body?.request_id)
  }
  return (body ?? (await res.text())) as T
}

export const json = (data: unknown): RequestInit => ({ body: JSON.stringify(data) })
