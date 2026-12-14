import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { DashboardState } from '../types'
import { ActivityLog } from './ActivityLog'
import { Applications } from './Applications'
import { Notes } from './Notes'
import { Orders } from './Orders'

const TABS = ['Orders', 'Notes', 'Applications', 'Log'] as const
type Tab = (typeof TABS)[number]
const EMPTY: DashboardState = { orders: [], notes: [], applications: [], activity: [] }

export function ActivityDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>('Orders')
  const [state, setState] = useState<DashboardState>(EMPTY)
  const [error, setError] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setState(await api.state())
      setError(false)
    } catch {
      setError(true)
    }
  }, [])

  useEffect(() => {
    if (!open) return
    refresh()
    const id = setInterval(refresh, 2000)
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => {
      clearInterval(id)
      window.removeEventListener('keydown', onKey)
    }
  }, [open, refresh, onClose])

  const counts: Record<Tab, number> = {
    Orders: state.orders.length,
    Notes: state.notes.length,
    Applications: state.applications.length,
    Log: state.activity.length,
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
            <p className="text-xs text-stone-500">Live from the database · updates every 2s</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="grid size-9 place-items-center rounded-full hover:bg-stone-200 dark:hover:bg-stone-800">
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </header>
        <nav className="flex gap-1 px-4 py-2" role="tablist">
          {TABS.map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`rounded-full px-3 py-1.5 text-sm font-medium transition ${
                tab === t ? 'bg-stone-900 text-white dark:bg-white dark:text-stone-900' : 'text-stone-500 hover:bg-stone-200 dark:hover:bg-stone-800'
              }`}
            >
              {t} <span className="opacity-50">{counts[t]}</span>
            </button>
          ))}
        </nav>
        {error && <p className="px-5 text-xs text-red-600">Can’t reach the API.</p>}
        <div className="flex min-h-0 flex-1 flex-col p-4 pt-2">
          {tab === 'Orders' && <Orders orders={state.orders} onChange={refresh} />}
          {tab === 'Notes' && <Notes notes={state.notes} />}
          {tab === 'Applications' && <Applications applications={state.applications} />}
          {tab === 'Log' && <ActivityLog activity={state.activity} />}
        </div>
      </aside>
    </>
  )
}
