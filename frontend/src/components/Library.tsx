import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { api } from '../api'
import { formatDateTime, isRecent, timeAgo } from '../format'
import { useLiveCollection } from '../lib/useLiveCollection'
import type { Activity, Application, Note, ResearchJob, SabiDoc } from '../types'
import { ActivityLog } from './ActivityLog'
import { Markdown } from './Markdown'
import { ProductCard } from './ResearchCard'

type Tab = 'docs' | 'reminders' | 'research' | 'applications' | 'activity'
const STATUSES = ['Applied', 'Interview', 'Offer', 'Rejected', 'Withdrawn']

interface PendingDelete {
  collection: 'notes' | 'applications'
  id: string
  label: string
  timer: number
}

/**
 * Everything Sabi has saved for the user, live from Firestore:
 *   Docs & notes · Reminders · Applications · Activity (the audit trail of every tool call).
 */
export function Library({ uid, onOpenChat }: { uid: string; onOpenChat: (chatId: string) => void }) {
  const [tab, setTab] = useState<Tab>(() => {
    const t = new URLSearchParams(window.location.search).get('tab') // e.g. from a reminder notification
    return t === 'reminders' || t === 'research' || t === 'applications' || t === 'activity' ? t : 'docs'
  })
  const [q, setQ] = useState('')
  const [pending, setPending] = useState<PendingDelete | null>(null)
  const [error, setError] = useState<string | null>(null)

  const notes = useLiveCollection<Note>(uid, 'notes', 300)
  const docs = useLiveCollection<SabiDoc>(uid, 'docs', 200)
  const applications = useLiveCollection<Application>(uid, 'applications', 200)
  const activity = useLiveCollection<Activity>(uid, 'activity', 100)
  const researchJobs = useLiveCollection<ResearchJob>(uid, 'research', 100)
  const [openJob, setOpenJob] = useState<string | null>(null)

  const hidden = (id: string) => pending?.id === id
  const match = (...fields: (string | null | undefined)[]) => {
    const t = q.trim().toLowerCase()
    return !t || fields.some((f) => f?.toLowerCase().includes(t))
  }

  const plainNotes = notes.rows.filter((n) => !n.remindAt && !hidden(n.id) && match(n.text))
  const reminders = notes.rows.filter((n) => n.remindAt && !hidden(n.id) && match(n.text))
  const docRows = docs.rows.filter((d) => match(d.title, d.summary))
  const jobs = researchJobs.rows.filter((j) => match(j.task, j.summary, ...j.products.map((p) => p.title)))
  const apps = applications.rows.filter((a) => !hidden(a.id) && match(a.company, a.role, a.status))

  const now = Date.now()
  const upcoming = reminders
    .filter((r) => !r.done && new Date(r.remindAt!).getTime() >= now - 60_000)
    .sort((a, b) => new Date(a.remindAt!).getTime() - new Date(b.remindAt!).getTime())
  const past = reminders.filter((r) => !upcoming.includes(r))

  const remove = (collection: 'notes' | 'applications', id: string, label: string) => {
    if (pending) {
      window.clearTimeout(pending.timer)
      void api.deleteLibrary(pending.collection, pending.id).catch(() => {})
    }
    const timer = window.setTimeout(() => {
      api.deleteLibrary(collection, id).catch((e) => setError((e as Error).message))
      setPending(null)
    }, 5000)
    setPending({ collection, id, label, timer })
  }

  useEffect(() => {
    if (!pending) return
    const flush = () => void api.deleteLibrary(pending.collection, pending.id).catch(() => {})
    window.addEventListener('pagehide', flush)
    return () => window.removeEventListener('pagehide', flush)
  }, [pending])

  const edit = (collection: 'notes' | 'applications', id: string, changes: Record<string, unknown>) =>
    api.editLibrary(collection, id, changes).catch((e) => setError((e as Error).message))

  const tabs: { key: Tab; label: string; count: number }[] = [
    { key: 'docs', label: 'Docs & notes', count: plainNotes.length + docRows.length },
    { key: 'reminders', label: 'Reminders', count: upcoming.length },
    { key: 'research', label: 'Research', count: jobs.length },
    { key: 'applications', label: 'Applications', count: apps.length },
    { key: 'activity', label: 'Activity', count: activity.rows.length },
  ]
  const loadError = notes.error || docs.error || applications.error || activity.error || researchJobs.error

  return (
    <div className="mx-auto w-full max-w-4xl px-4 py-6 sm:py-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-2xl font-semibold sm:text-3xl">Library</h1>
          <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">Everything Sabi don save for you, in one place.</p>
        </div>
        {tab !== 'activity' && (
          <label className="flex w-full items-center gap-2 rounded-xl bg-white/80 px-3 py-2 ring-1 ring-stone-200 focus-within:ring-brand-500 sm:w-64 dark:bg-ink-900/70 dark:ring-white/10">
            <svg viewBox="0 0 24 24" className="size-4 text-stone-400" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14zM20 20l-3.5-3.5" />
            </svg>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search library" aria-label="Search library" className="w-full bg-transparent text-sm outline-none placeholder:text-stone-400" />
          </label>
        )}
      </div>

      <nav role="tablist" data-scroll-x className="no-scrollbar mt-6 flex gap-1 overflow-x-auto border-b border-stone-200 dark:border-white/10">
        {tabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={`-mb-px shrink-0 border-b-2 px-3 pb-2.5 pt-1 text-sm font-medium transition ${
              tab === t.key ? 'border-brand-600 text-stone-900 dark:text-white' : 'border-transparent text-stone-500 hover:text-stone-800 dark:hover:text-stone-200'
            } ${t.key === 'activity' ? 'ml-auto text-xs' : ''}`}
          >
            {t.label}
            {t.count > 0 && <span className="ml-1.5 rounded-full bg-stone-200 px-1.5 py-px text-[11px] text-stone-600 dark:bg-stone-800 dark:text-stone-300">{t.count}</span>}
          </button>
        ))}
      </nav>

      {(error || loadError) && <p className="mt-3 text-sm text-red-600">{error || `Couldn’t load: ${loadError}`}</p>}

      <div className="mt-5">
        {tab === 'docs' &&
          (plainNotes.length + docRows.length === 0 ? (
            <Empty icon="📝" title={q ? 'Nothing matches your search' : 'No docs or notes yet'}>
              {!q && <>Tell Sabi “write am down…”, or ask it to make a doc, sheet or slides. Everything lands here.</>}
            </Empty>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {docRows.map((d) => (
                <Card key={d.id} fresh={isRecent(d.createdAt)} href={d.url} label={`Open ${d.title} in ${KIND[d.kind ?? 'doc'].app}`}>
                  <div className="pointer-events-none flex items-start gap-3">
                    <span className={`grid size-9 shrink-0 place-items-center rounded-lg text-lg ${KIND[d.kind ?? 'doc'].tint}`}>{KIND[d.kind ?? 'doc'].icon}</span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium">{d.title}</p>
                      {d.summary && <p className="mt-1 line-clamp-2 text-sm text-stone-500 dark:text-stone-400">{d.summary}</p>}
                    </div>
                  </div>
                  <Footer createdAt={d.createdAt} chatId={d.chatId} onOpenChat={onOpenChat}>
                    <a href={d.url} target="_blank" rel="noreferrer" className="font-medium text-brand-600 hover:underline">
                      Open in {KIND[d.kind ?? 'doc'].app} ↗
                    </a>
                  </Footer>
                </Card>
              ))}
              {plainNotes.map((n) => (
                <Card key={n.id} fresh={isRecent(n.createdAt)}>
                  <p className="whitespace-pre-wrap leading-relaxed [overflow-wrap:anywhere]">{n.text}</p>
                  <Footer createdAt={n.createdAt} chatId={n.chatId} onOpenChat={onOpenChat}>
                    <TrashButton label="Delete note" onClick={() => remove('notes', n.id, 'Note')} />
                  </Footer>
                </Card>
              ))}
            </div>
          ))}

        {tab === 'reminders' &&
          (reminders.length === 0 ? (
            <Empty icon="⏰" title={q ? 'Nothing matches your search' : 'No reminders yet'}>
              {!q && <>Say “remind me…” with a time, and Sabi will keep it here.</>}
            </Empty>
          ) : (
            <div className="space-y-6">
              <ReminderList title="Upcoming" items={upcoming} onToggle={(n) => edit('notes', n.id, { done: !n.done })} onDelete={(n) => remove('notes', n.id, 'Reminder')} onOpenChat={onOpenChat} />
              <ReminderList title="Past & done" items={past} muted onToggle={(n) => edit('notes', n.id, { done: !n.done })} onDelete={(n) => remove('notes', n.id, 'Reminder')} onOpenChat={onOpenChat} />
            </div>
          ))}

        {tab === 'research' &&
          (jobs.length === 0 ? (
            <Empty icon="🔎" title={q ? 'Nothing matches your search' : 'No research yet'}>
              {!q && <>Ask Sabi to find something, e.g. “I wan buy rechargeable fan under 40k”. Results stay here.</>}
            </Empty>
          ) : (
            <ul className="space-y-2">
              {jobs.map((j) => {
                const open = openJob === j.id
                return (
                  <li key={j.id} className="overflow-hidden rounded-2xl border border-stone-200 bg-white/80 dark:border-white/10 dark:bg-ink-900/70">
                    <button onClick={() => setOpenJob(open ? null : j.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left">
                      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-stone-100 dark:bg-stone-800">🔎</span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium">{j.task}</p>
                        <p className="text-xs text-stone-500 dark:text-stone-400">
                          {timeAgo(j.createdAt)}
                          {j.products.length > 0 && ` · ${j.products.length} products`}
                          {j.sources.length > 0 && ` · ${j.sources.length} sources`}
                          {j.status !== 'done' && ` · ${j.status === 'running' ? 'running…' : j.status === 'cancelled' ? 'stopped' : 'didn’t finish'}`}
                        </p>
                      </div>
                      <span className="text-stone-400">{open ? '▴' : '▾'}</span>
                    </button>
                    {open && (
                      <div className="border-t border-stone-100 dark:border-white/10">
                        {j.products.length > 0 && (
                          <div className="flex snap-x gap-3 overflow-x-auto bg-stone-50/60 px-4 py-3 dark:bg-stone-950/40">
                            {j.products.map((p) => (
                              <ProductCard key={p.url} p={p} />
                            ))}
                          </div>
                        )}
                        {j.summary && (
                          <div className="px-4 py-3 text-sm leading-relaxed">
                            <Markdown text={j.summary} />
                          </div>
                        )}
                        {j.chatId && (
                          <div className="px-4 pb-3">
                            <button onClick={() => onOpenChat(j.chatId!)} className="text-xs font-medium text-brand-700 hover:underline dark:text-brand-500">
                              Open chat →
                            </button>
                          </div>
                        )}
                      </div>
                    )}
                  </li>
                )
              })}
            </ul>
          ))}

        {tab === 'applications' &&
          (apps.length === 0 ? (
            <Empty icon="💼" title={q ? 'Nothing matches your search' : 'No applications yet'}>
              {!q && <>Tell Sabi “track my application to…” and follow it from Applied to Offer.</>}
            </Empty>
          ) : (
            <ul className="divide-y divide-stone-200 overflow-hidden rounded-2xl border border-stone-200 bg-white/80 dark:divide-white/10 dark:border-white/10 dark:bg-ink-900/70">
              {apps.map((a) => (
                <li key={a.id} className={`flex flex-wrap items-center gap-3 px-4 py-3 ${isRecent(a.updatedAt) ? 'flash-in' : ''}`}>
                  <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-stone-100 text-sm font-semibold dark:bg-stone-800">{a.company[0]?.toUpperCase()}</span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{a.company}</p>
                    <p className="truncate text-xs text-stone-500 dark:text-stone-400">
                      {a.role !== 'Not specified' ? `${a.role} · ` : ''}
                      {new Date(a.createdAt).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}
                    </p>
                  </div>
                  <select
                    value={STATUSES.includes(a.status) ? a.status : a.status}
                    onChange={(e) => edit('applications', a.id, { status: e.target.value })}
                    aria-label={`Status for ${a.company}`}
                    className={`rounded-full border-0 py-1 pl-3 pr-7 text-xs font-medium outline-none ring-1 ring-inset ${statusStyle(a.status)}`}
                  >
                    {[...new Set([...STATUSES, a.status])].map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                  <TrashButton label={`Delete ${a.company} application`} onClick={() => remove('applications', a.id, `${a.company} application`)} />
                </li>
              ))}
            </ul>
          ))}

        {tab === 'activity' && (
          <div className="flex max-h-[70vh] min-h-0 flex-col">
            <p className="mb-3 text-sm text-stone-500 dark:text-stone-400">Every action Sabi took for you, with timing. Failures show in red.</p>
            <ActivityLog activity={activity.rows} />
          </div>
        )}
      </div>

      {pending && (
        <div role="status" className="fixed bottom-6 left-1/2 z-50 flex -translate-x-1/2 items-center gap-4 rounded-full bg-stone-900 py-2.5 pl-5 pr-2 text-sm text-white shadow-xl dark:bg-stone-100 dark:text-stone-900">
          <span>{pending.label} deleted</span>
          <button
            onClick={() => {
              window.clearTimeout(pending.timer)
              setPending(null)
            }}
            className="rounded-full px-3 py-1 font-semibold text-brand-500 hover:bg-white/10 dark:text-brand-700"
          >
            Undo
          </button>
        </div>
      )}
    </div>
  )
}

const KIND = {
  doc: { icon: '📄', app: 'Google Docs', tint: 'bg-sky-100 dark:bg-sky-900/40' },
  sheet: { icon: '📊', app: 'Google Sheets', tint: 'bg-emerald-100 dark:bg-emerald-900/40' },
  slides: { icon: '📽️', app: 'Google Slides', tint: 'bg-amber-100 dark:bg-amber-900/40' },
} as const

function ReminderList({ title, items, muted, onToggle, onDelete, onOpenChat }: {
  title: string
  items: Note[]
  muted?: boolean
  onToggle: (n: Note) => void
  onDelete: (n: Note) => void
  onOpenChat: (id: string) => void
}) {
  const sorted = useMemo(() => items, [items])
  if (!sorted.length) return null
  return (
    <section>
      <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-stone-500">{title}</h2>
      <ul className="space-y-2">
        {sorted.map((n) => (
          <li key={n.id} className={`flex items-start gap-3 rounded-2xl border border-stone-200 bg-white/80 px-4 py-3 dark:border-white/10 dark:bg-ink-900/70 ${isRecent(n.createdAt) ? 'flash-in' : ''}`}>
            <button
              onClick={() => onToggle(n)}
              role="checkbox"
              aria-checked={!!n.done}
              aria-label={n.done ? 'Mark as not done' : 'Mark as done'}
              className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border-2 transition ${n.done ? 'border-brand-600 bg-brand-600 text-white' : 'border-stone-300 hover:border-brand-500 dark:border-stone-600'}`}
            >
              {n.done && (
                <svg viewBox="0 0 24 24" className="size-3" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round">
                  <path d="M5 12l5 5L20 7" />
                </svg>
              )}
            </button>
            <div className="min-w-0 flex-1">
              <p className={`leading-snug ${n.done ? 'text-stone-400 line-through' : muted ? 'text-stone-500' : ''}`}>{n.text}</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-stone-500">
                <span className={`rounded-full px-2 py-0.5 font-medium ${muted ? 'bg-stone-100 dark:bg-stone-800' : 'bg-violet-100 text-violet-800 dark:bg-violet-900/40 dark:text-violet-300'}`}>
                  ⏰ {formatDateTime(n.remindAt!)}
                </span>
                {n.chatId && (
                  <button onClick={() => onOpenChat(n.chatId!)} className="hover:text-brand-600 hover:underline">
                    Open chat
                  </button>
                )}
              </div>
            </div>
            <TrashButton label="Delete reminder" onClick={() => onDelete(n)} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function Card({ children, fresh, href, label }: { children: ReactNode; fresh?: boolean; href?: string; label?: string }) {
  return (
    <div
      className={`group relative flex min-w-0 flex-col justify-between gap-3 rounded-2xl [overflow-wrap:anywhere] border border-stone-200 bg-white/80 p-4 dark:border-white/10 dark:bg-ink-900/70 ${fresh ? 'flash-in' : ''} ${
        href ? 'transition hover:border-stone-300 hover:shadow-sm dark:hover:border-stone-700' : ''
      }`}
    >
      {/* The whole card opens the file; controls in the footer sit above this link (z-10). */}
      {href && <a href={href} target="_blank" rel="noreferrer" aria-label={label} className="absolute inset-0 z-0 rounded-2xl" />}
      {children}
    </div>
  )
}

function Footer({ createdAt, chatId, onOpenChat, children }: { createdAt: string; chatId?: string | null; onOpenChat: (id: string) => void; children?: ReactNode }) {
  return (
    <div className="relative z-10 flex items-center gap-3 text-xs text-stone-500 dark:text-stone-400">
      <span>{timeAgo(createdAt)}</span>
      {chatId && (
        <button onClick={() => onOpenChat(chatId)} className="hover:text-brand-600 hover:underline">
          Open chat
        </button>
      )}
      <span className="ml-auto flex items-center gap-2">{children}</span>
    </div>
  )
}

function TrashButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} aria-label={label} title={label} className="grid size-8 shrink-0 place-items-center rounded-lg text-stone-400 transition hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/40">
      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
      </svg>
    </button>
  )
}

function Empty({ icon, title, children }: { icon: string; title: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-stone-300 px-6 py-14 text-center dark:border-stone-700">
      <p className="text-3xl">{icon}</p>
      <p className="mt-3 font-medium">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-sm text-sm text-stone-500 dark:text-stone-400">{children}</p>}
    </div>
  )
}

function statusStyle(status: string): string {
  const s = status.toLowerCase()
  if (s.includes('offer')) return 'bg-brand-50 text-brand-700 ring-brand-200 dark:bg-brand-700/20 dark:text-brand-100 dark:ring-brand-700'
  if (s.includes('interview')) return 'bg-sky-50 text-sky-800 ring-sky-200 dark:bg-sky-900/30 dark:text-sky-300 dark:ring-sky-800'
  if (s.includes('reject') || s.includes('withdraw')) return 'bg-red-50 text-red-700 ring-red-200 dark:bg-red-950/40 dark:text-red-300 dark:ring-red-900'
  return 'bg-stone-50 text-stone-700 ring-stone-200 dark:bg-stone-800 dark:text-stone-300 dark:ring-stone-700'
}
