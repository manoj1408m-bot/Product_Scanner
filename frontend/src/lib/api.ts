const API_BASE = import.meta.env.VITE_API_BASE_URL || ''

export function getStoredToken(): string | null {
  return localStorage.getItem('niyam360_token')
}

export function setStoredToken(token: string | null) {
  if (token) {
    localStorage.setItem('niyam360_token', token)
  } else {
    localStorage.removeItem('niyam360_token')
  }
}

export function resolveApiUrl(path: string): string {
  if (!path) return ''
  if (path.startsWith('http://') || path.startsWith('https://')) return path
  return `${API_BASE}${path}`
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(options.headers || {})

  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, { ...options, headers })
  } catch {
    throw new Error('Network unreachable. Offline draft mode is available for local capture.')
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const err = await res.json()
      message = err.detail || err.message || message
    } catch {
      // ignore json parse failure
    }
    if (res.status === 404 && (message === 'Not Found' || message.startsWith('Request failed'))) {
      message = 'Backend endpoint unavailable. Please retry after the service is restored.'
    }
    throw new Error(message)
  }

  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(path: string) => request<T>(path, { method: 'GET' }),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: 'POST',
      body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
    }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: JSON.stringify(body ?? {}) }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
  downloadBlob: async (path: string): Promise<Blob> => {
    const token = getStoredToken()
    const res = await fetch(`${API_BASE}${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) throw new Error('Failed to download file.')
    return res.blob()
  },
  streamGet: async (
    path: string,
    opts: {
      signal?: AbortSignal
      onEvent: (event: string, data: any) => void
    },
  ): Promise<void> => {
    const token = getStoredToken()
    const res = await fetch(`${API_BASE}${path}`, {
      method: 'GET',
      signal: opts.signal,
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) {
      throw new Error(`Lookup stream failed (${res.status})`)
    }
    if (!res.body) {
      throw new Error('Streaming not supported in this browser.')
    }
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() || ''
      for (const blk of blocks) {
        let evName = 'message'
        let dataStr = ''
        for (const line of blk.split('\n')) {
          if (line.startsWith('event:')) evName = line.slice(6).trim()
          else if (line.startsWith('data:')) dataStr += line.slice(5).trim()
        }
        if (dataStr) {
          try {
            opts.onEvent(evName, JSON.parse(dataStr))
          } catch {
            // ignore malformed event payload
          }
        }
      }
    }
  },
}
