import axios, { AxiosError } from 'axios'

export const http = axios.create({ baseURL: '/api', withCredentials: true })

http.interceptors.response.use(
  (r) => r,
  (err: AxiosError<{ detail?: unknown }>) => {
    const d = err.response?.data?.detail
    const message = typeof d === 'string' ? d : Array.isArray(d) ? d.map((x: { msg?: string }) => x.msg).join('; ') : err.message
    if (err.response?.status === 401 && !location.pathname.startsWith('/login')) {
      window.dispatchEvent(new CustomEvent('agentx:unauthorized'))
    }
    return Promise.reject(new Error(message))
  },
)

export const api = {
  get: <T>(url: string, params?: object) => http.get<T>(url, { params }).then((r) => r.data),
  post: <T>(url: string, body?: unknown, params?: object) => http.post<T>(url, body, { params }).then((r) => r.data),
  put: <T>(url: string, body?: unknown) => http.put<T>(url, body).then((r) => r.data),
  patch: <T>(url: string, body?: unknown) => http.patch<T>(url, body).then((r) => r.data),
  del: <T>(url: string, params?: object) => http.delete<T>(url, { params }).then((r) => r.data),
}

export type StreamEvent = { type: string; [k: string]: unknown }

/** Follows a server-sent event stream. Returns a function that closes it. */
export function follow(url: string, onEvent: (e: StreamEvent) => void, onEnd?: () => void): () => void {
  const es = new EventSource(`/api${url}`, { withCredentials: true })
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data) as StreamEvent
    onEvent(ev)
    if (ev.type === 'done') {
      es.close()
      onEnd?.()
    }
  }
  es.onerror = () => {
    es.close()
    onEnd?.()
  }
  return () => es.close()
}

/** POST that streams SSE back (used by the terminal). */
export async function postStream(url: string, body: unknown, onEvent: (e: StreamEvent) => void, signal?: AbortSignal) {
  const res = await fetch(`/api${url}`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!res.ok || !res.body) throw new Error((await res.json().catch(() => ({}))).detail ?? `HTTP ${res.status}`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buf = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const parts = buf.split('\n\n')
    buf = parts.pop() ?? ''
    for (const p of parts) {
      const line = p.split('\n').find((l) => l.startsWith('data:'))
      if (line) onEvent(JSON.parse(line.slice(5)))
    }
  }
}
