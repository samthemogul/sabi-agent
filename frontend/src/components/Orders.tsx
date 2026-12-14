import { useState } from 'react'
import { api } from '../api'
import { isRecent, timeAgo } from '../format'
import type { Order, OrderStatus } from '../types'
import { Empty, ExampleBadge, Panel } from './Panel'

const FLOW: OrderStatus[] = ['pending', 'preparing', 'delivered']

const STATUS_STYLE: Record<OrderStatus, string> = {
  pending: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300',
  preparing: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300',
  delivered: 'bg-brand-100 text-brand-700 dark:bg-brand-700/30 dark:text-brand-100',
  cancelled: 'bg-stone-200 text-stone-600 dark:bg-stone-800 dark:text-stone-400',
}

export function Orders({ orders, onChange }: { orders: Order[]; onChange: () => void }) {
  return (
    <Panel title="Orders" count={orders.length} hint="Tap a status to move it along">
      {orders.length === 0 ? (
        <Empty>No orders yet. Try: “Abeg, order two jollof rice and one chicken, deliver to Bariga by 7pm.”</Empty>
      ) : (
        <ul className="space-y-2">
          {orders.map((o) => (
            <OrderCard key={o.id} order={o} onChange={onChange} />
          ))}
        </ul>
      )}
    </Panel>
  )
}

function OrderCard({ order, onChange }: { order: Order; onChange: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function setStatus(status: OrderStatus) {
    if (status === order.status) return
    setBusy(true)
    setError(null)
    try {
      await api.setOrderStatus(order.id, status)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <li className={`rounded-xl border border-stone-200 p-3 dark:border-stone-800 ${isRecent(order.created_at) ? 'flash-in' : ''}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium leading-snug">
            {order.items.map((i) => `${i.quantity} × ${i.name}`).join(', ')}
          </p>
          <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">
            {[order.customer_name, order.delivery_address && `📍 ${order.delivery_address}`, order.delivery_time && `🕖 ${order.delivery_time}`]
              .filter(Boolean)
              .join(' · ') || 'No delivery details'}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <span className="text-xs text-stone-400">#{order.id} · {timeAgo(order.created_at)}</span>
          {order.is_example && <ExampleBadge />}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5" role="group" aria-label="Order status">
        {FLOW.map((s) => (
          <button
            key={s}
            disabled={busy}
            onClick={() => setStatus(s)}
            aria-pressed={order.status === s}
            className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize transition disabled:opacity-50 ${
              order.status === s
                ? STATUS_STYLE[s]
                : 'text-stone-400 hover:bg-stone-100 hover:text-stone-700 dark:hover:bg-stone-800 dark:hover:text-stone-200'
            }`}
          >
            {s}
          </button>
        ))}
      </div>
      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
    </li>
  )
}
