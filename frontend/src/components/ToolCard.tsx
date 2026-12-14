import { formatDateTime } from '../format'
import type { ChatItem } from '../lib/useSabiChat'

type ToolItem = Extract<ChatItem, { kind: 'tool' }>

const META: Record<string, { icon: string; title: string }> = {
  create_order: { icon: '🛍️', title: 'Order placed' },
  list_orders: { icon: '📋', title: 'Checked orders' },
  save_note: { icon: '📝', title: 'Note saved' },
  list_notes: { icon: '📒', title: 'Checked notes' },
  track_application: { icon: '💼', title: 'Application tracked' },
  update_application_status: { icon: '🔁', title: 'Application updated' },
  send_email: { icon: '✉️', title: 'Email sent' },
  get_activity_log: { icon: '🧾', title: 'Checked activity' },
}

const str = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : undefined)

function Body({ tool, r }: { tool: string; r: Record<string, unknown> }) {
  switch (tool) {
    case 'create_order':
      return (
        <>
          <p className="font-medium">{str(r.summary)}</p>
          <p className="mt-1 text-xs text-stone-500 dark:text-stone-400">
            Order #{str(r.order_id)} · <span className="capitalize">{str(r.status)}</span>
          </p>
        </>
      )
    case 'save_note':
      return (
        <>
          <p className="font-medium">{str(r.text)}</p>
          {str(r.remind_at) && <p className="mt-1 text-xs text-violet-700 dark:text-violet-300">⏰ {formatDateTime(str(r.remind_at)!)}</p>}
        </>
      )
    case 'track_application':
      return (
        <>
          <p className="font-medium">{str(r.company)}</p>
          <p className="mt-1 text-xs text-stone-500 dark:text-stone-400">
            {str(r.role)} · {str(r.status)}
          </p>
        </>
      )
    case 'update_application_status': {
      const a = (r.application ?? {}) as Record<string, unknown>
      return (
        <p className="font-medium">
          {str(a.company)} → {str(a.status)}
        </p>
      )
    }
    case 'send_email':
      return (
        <>
          <p className="font-medium">To {str(r.to)}</p>
          <p className="mt-1 text-xs text-stone-500 dark:text-stone-400">“{str(r.subject)}”</p>
        </>
      )
    default:
      return r.count != null ? <p className="text-xs text-stone-500 dark:text-stone-400">{str(r.count)} found</p> : null
  }
}

export function ToolCard({ item }: { item: ToolItem }) {
  const meta = META[item.tool] ?? { icon: '🛠️', title: item.tool }
  if (!item.ok) {
    return (
      <div className="w-full max-w-sm rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm dark:border-red-900/60 dark:bg-red-950/40">
        <p className="font-medium text-red-800 dark:text-red-300">
          {meta.icon} {item.tool} failed
        </p>
        {item.error && <p className="mt-1 text-xs text-red-700 dark:text-red-400">{item.error}</p>}
      </div>
    )
  }
  return (
    <div className="w-full max-w-sm rounded-2xl border border-stone-200 bg-white px-4 py-3 text-sm shadow-sm dark:border-stone-800 dark:bg-stone-900">
      <div className="mb-1.5 flex items-center gap-2 text-xs font-medium text-brand-700 dark:text-brand-500">
        <span className="grid size-5 place-items-center rounded-full bg-brand-50 dark:bg-brand-700/25">✓</span>
        {meta.title}
        <span className="ml-auto font-mono text-[10px] font-normal text-stone-400">{item.tool}</span>
      </div>
      {item.result ? <Body tool={item.tool} r={item.result} /> : <p className="text-xs text-stone-400">Done.</p>}
    </div>
  )
}
