import { idToken } from './lib/auth'
import type { Order, OrderStatus } from './types'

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
  setOrderStatus: (id: string, status: OrderStatus) =>
    request<Order>(`/api/orders/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
}
