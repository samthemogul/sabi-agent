import { useEffect, useState } from 'react'
import { useAuth } from '../lib/auth'
import { useLiveCollection } from '../lib/useLiveCollection'
import type { Activity, Application, Note, Order } from '../types'
import { ActivityLog } from './ActivityLog'
import { Applications } from './Applications'
import { Notes } from './Notes'
import { Orders } from './Orders'

const TABS = ['Orders', 'Notes', 'Applications', 'Log'] as const
type Tab = (typeof TABS)[number]

export function ActivityDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>('Orders')
  const uid = useAuth().user?.uid
  // Live Firestore listeners: updates arrive the moment a tool writes. No polling.
  const orders = useLiveCollection<Order>(uid, 'orders')
  const notes = useLiveCollection<Note>(uid, 'notes')
  const applications = useLiveCollection<Application>(uid, 'applications')
  const activity = useLiveCollection<Activity>(uid, 'activity')
  const error = orders.error || notes.error || applications.error || activity.error

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  const counts: Record<Tab, number> = {
    Orders: orders.rows.length,
    Notes: notes.rows.length,
    Applications: applications.rows.length,
    Log: activity.rows.length,
  }

  return (
    <>
      <div
        onClick={onClose}
        className={`fixed inset-0 z-30 bg-stone-950/30 backdrop-blur-[2px] transition-opacity ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
      />
      <aside
        aria-hidden={!open}
        className={`fixed inset-y-0 right-0 z-40 flex w-full flex-col bg-stone-50 shadow-2xl transition-[transform,visibility] duration-300 sm:max-w-lg dark:bg-stone-950 ${
          open ? 'visible translate-x-0' : 'invisible translate-x-full'
        }`}
      >
        <header className="flex items-center justify-between px-5 pb-2 pt-5">
          <div>
            <h2 className="text-lg font-semibold">Wetin Sabi don do</h2>
            <p className="text-xs text-stone-500">Live from your account</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="grid size-9 place-items-center rounded-full hover:bg-stone-200 dark:hover:bg-stone-800">
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </header>
        <nav className="flex gap-1 overflow-x-auto px-4 py-2" role="tablist">
          {TABS.map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`shrink-0 rounded-full px-3 py-1.5 text-sm font-medium transition ${
                tab === t ? 'bg-stone-900 text-white dark:bg-white dark:text-stone-900' : 'text-stone-500 hover:bg-stone-200 dark:hover:bg-stone-800'
              }`}
            >
              {t} <span className="opacity-50">{counts[t]}</span>
            </button>
          ))}
        </nav>
        {error && <p className="px-5 text-xs text-red-600">Couldn’t load: {error}</p>}
        <div className="flex min-h-0 flex-1 flex-col p-4 pt-2">
          {tab === 'Orders' && <Orders orders={orders.rows} onChange={() => {}} />}
          {tab === 'Notes' && <Notes notes={notes.rows} />}
          {tab === 'Applications' && <Applications applications={applications.rows} />}
          {tab === 'Log' && <ActivityLog activity={activity.rows} />}
        </div>
      </aside>
    </>
  )
}
