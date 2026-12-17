import { idToken } from './lib/auth'

export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${await idToken()}`, ...init?.headers },
  })
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}))
    throw new Error(detail.detail ?? `Request failed (${res.status})`)
  }
  return res.json() as Promise<T>
}

export const api = {
  me: () => request<{ uid: string; displayName: string | null; preferredLanguage: string }>('/api/me'),
  /** Short-lived token that identifies this user to the agent's tools for one conversation. */
  createSession: (chatId: string) =>
    request<{ session_token: string; expires_at: number }>('/api/sessions', { method: 'POST', body: JSON.stringify({ chat_id: chatId }) }),
  /** Deletes a chat and all its messages (server-side; clients can't delete chats directly). */
  deleteChat: (chatId: string) => request<{ ok: boolean; deleted_messages: number }>(`/api/chats/${chatId}`, { method: 'DELETE' }),
  /** Library edits the app is allowed to make (see backend tools.LIBRARY_EDITS). */
  editLibrary: (collection: 'notes' | 'applications', id: string, changes: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/library/${collection}/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteLibrary: (collection: 'notes' | 'applications', id: string) =>
    request<{ ok: boolean }>(`/api/library/${collection}/${id}`, { method: 'DELETE' }),
  cancelResearch: (jobId: string) => request<{ ok: boolean; status: string }>(`/api/research/${jobId}/cancel`, { method: 'POST' }),
  titleChat: (chatId: string) => request<{ title: string; titleSource: string }>(`/api/chats/${chatId}/title`, { method: 'POST' }),
  pushConfig: () => request<{ available: boolean; public_key: string | null }>('/api/push/config'),
  pushSubscribe: (sub: PushSubscriptionJSON) => request<{ ok: boolean }>('/api/push/subscribe', { method: 'POST', body: JSON.stringify(sub) }),
  pushUnsubscribe: (sub: PushSubscriptionJSON) => request<{ ok: boolean }>('/api/push/unsubscribe', { method: 'POST', body: JSON.stringify(sub) }),
  pushTest: () => request<{ sent: number }>('/api/push/test', { method: 'POST' }),
  googleStatus: () => request<GoogleStatus>('/api/integrations/google'),
  connectors: () => request<ConnectorsStatus>('/api/connectors'),
  /** Sends the browser to Google's consent screen; Google returns to `returnTo` with ?google=… */
  connectGoogle: async (opts: { calendar?: boolean; drive?: boolean; returnTo?: string } = {}) => {
    const { auth_url } = await request<{ auth_url: string }>('/api/integrations/google/connect', {
      method: 'POST',
      body: JSON.stringify({ calendar: !!opts.calendar, drive: !!opts.drive, return_to: opts.returnTo ?? window.location.pathname }),
    })
    window.location.assign(auth_url)
  },
  disconnectGoogle: () => request<{ ok: boolean }>('/api/integrations/google', { method: 'DELETE' }),
}

export interface GoogleStatus {
  available: boolean
  connected: boolean
  email: string | null
  calendar: boolean
  drive: boolean
}

export interface ConnectorsStatus {
  google: GoogleStatus
  email: { available: boolean; provider: string | null }
  sms: { available: boolean; provider: string | null; daily_limit: number }
  research: { available: boolean; daily_limit: number }
}
