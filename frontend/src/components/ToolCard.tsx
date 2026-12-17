import { useState, type ReactNode } from 'react'
import { api } from '../api'
import { formatDateTime } from '../format'
import type { ChatItem } from '../lib/useSabiChat'
import { ResearchCard } from './ResearchCard'

type ToolItem = Extract<ChatItem, { kind: 'tool' }>

const META: Record<string, { icon: string; title: string }> = {
  save_note: { icon: '📝', title: 'Saved to Library' },
  list_notes: { icon: '📒', title: 'Checked notes' },
  track_application: { icon: '💼', title: 'Application tracked' },
  update_application_status: { icon: '🔁', title: 'Application updated' },
  send_email: { icon: '✉️', title: 'Email sent' },
  send_sms: { icon: '💬', title: 'Text sent' },
  create_doc: { icon: '📄', title: 'Google Doc created' },
  create_sheet: { icon: '📊', title: 'Google Sheet created' },
  create_slides: { icon: '📽️', title: 'Google Slides created' },
  create_calendar_event: { icon: '📅', title: 'Added to Google Calendar' },
  end_of_day_report: { icon: '🌙', title: 'Your day' },
  get_activity_log: { icon: '🧾', title: 'Checked activity' },
  research: { icon: '🔎', title: 'Research' },
}

const FILE_APP: Record<string, string> = { doc: 'Google Docs', sheet: 'Google Sheets', slides: 'Google Slides' }

const str = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : undefined)
const obj = (v: unknown) => (v && typeof v === 'object' ? (v as Record<string, unknown>) : {})
const arr = (v: unknown) => (Array.isArray(v) ? v : [])

function OpenLink({ href, children }: { href?: string; children: ReactNode }) {
  if (!href) return null
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-stone-700 dark:bg-white dark:text-stone-900 dark:hover:bg-stone-200"
    >
      {children}
      <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
        <path d="M7 17L17 7M9 7h8v8" />
      </svg>
    </a>
  )
}

function Body({ tool, r }: { tool: string; r: Record<string, unknown> }) {
  switch (tool) {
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
      const a = obj(r.application)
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
    case 'send_sms':
      return (
        <>
          <p className="font-medium">To {str(r.to)}</p>
          <p className="mt-1 line-clamp-3 text-sm text-stone-600 dark:text-stone-300">“{str(r.message)}”</p>
        </>
      )
    case 'create_doc':
    case 'create_sheet':
    case 'create_slides':
      return (
        <>
          <p className="font-medium">{str(r.title)}</p>
          <p className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">
            {r.rows != null ? `${str(r.rows)} rows · ` : r.slides != null ? `${str(r.slides)} slides · ` : ''}Saved in your Library and Google Drive
          </p>
          <OpenLink href={str(r.url)}>Open in {FILE_APP[str(r.kind) ?? 'doc']}</OpenLink>
        </>
      )
    case 'create_calendar_event':
      return (
        <>
          <p className="font-medium">{str(r.title)}</p>
          {str(r.start) && <p className="mt-1 text-xs text-violet-700 dark:text-violet-300">📅 {formatDateTime(str(r.start)!)}</p>}
          <OpenLink href={str(r.url)}>Open in Google Calendar</OpenLink>
        </>
      )
    case 'end_of_day_report': {
      const d = obj(r.digest)
      const c = obj(d.counts)
      const stat = (n: unknown, label: string) =>
        Number(n) > 0 ? (
          <span className="rounded-full bg-stone-100 px-2 py-0.5 dark:bg-stone-800">
            <b>{str(n)}</b> {label}
          </span>
        ) : null
      const open = arr(d.still_open)
      return (
        <>
          <p className="font-medium">
            {str(d.weekday)}, {str(d.date)}
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5 text-xs text-stone-600 dark:text-stone-300">
            {stat(c.reminders_today, 'reminders')}
            {stat(c.notes, 'notes')}
            {stat(c.applications, 'applications')}
            {stat(c.emails, 'emails')}
            {stat(c.texts, 'texts')}
            {stat(c.files, 'files')}
            {stat(c.reminders_tomorrow, 'tomorrow')}
          </div>
          {open.length > 0 && <p className="mt-2 text-xs text-amber-700 dark:text-amber-400">Still open: {open.slice(0, 3).map(String).join(' · ')}</p>}
          <OpenLink href={str(obj(r.doc).url)}>Open digest in Google Docs</OpenLink>
          {r.needs ? <ConnectGoogle calendar={false} label="Connect Google to save it as a Doc" /> : null}
        </>
      )
    }
    default:
      return r.count != null ? <p className="text-xs text-stone-500 dark:text-stone-400">{str(r.count)} found</p> : null
  }
}

function ConnectGoogle({ calendar, label }: { calendar: boolean; label?: string }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  return (
    <div className="mt-3">
      <button
        onClick={async () => {
          setBusy(true)
          setErr(null)
          try {
            await api.connectGoogle({ calendar })
          } catch (e) {
            setErr((e as Error).message)
            setBusy(false)
          }
        }}
        disabled={busy}
        className="inline-flex items-center gap-2 rounded-full bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-stone-700 disabled:opacity-60 dark:bg-white dark:text-stone-900"
      >
        <GoogleG className="size-3.5" />
        {busy ? 'Opening Google…' : (label ?? (calendar ? 'Allow Google Calendar' : 'Connect Google'))}
      </button>
      {err && <p className="mt-1 text-xs text-red-600">{err}</p>}
    </div>
  )
}

export function GoogleG({ className = 'size-4' }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden fill="currentColor">
      <path d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  )
}

export function ToolCard({ item }: { item: ToolItem }) {
  const meta = META[item.tool] ?? { icon: '🛠️', title: item.tool.replace(/_/g, ' ') }
  if (!item.ok) {
    const needsGoogle = item.needs === 'google' || item.needs === 'google_calendar'
    return (
      <div
        className={`w-full max-w-sm rounded-2xl border px-4 py-3 text-sm ${
          needsGoogle ? 'border-stone-200 bg-white dark:border-stone-800 dark:bg-stone-900' : 'border-red-200 bg-red-50 dark:border-red-900/60 dark:bg-red-950/40'
        }`}
      >
        <p className={`font-medium ${needsGoogle ? '' : 'text-red-800 dark:text-red-300'}`}>
          {meta.icon} {needsGoogle ? 'Google connection needed' : `${meta.title.replace(/ (sent|created|saved.*|tracked|updated)$/i, '')} didn’t go through`}
        </p>
        {item.error && <p className={`mt-1 text-xs ${needsGoogle ? 'text-stone-500' : 'text-red-700 dark:text-red-400'}`}>{item.error}</p>}
        {needsGoogle && <ConnectGoogle calendar={item.needs === 'google_calendar'} />}
      </div>
    )
  }
  if (item.tool === 'research') return <ResearchCard jobId={str(item.result?.job_id)} />
  return (
    <div className="w-full max-w-sm rounded-2xl border border-stone-200 bg-white px-4 py-3 text-sm shadow-sm dark:border-stone-800 dark:bg-stone-900">
      <div className="mb-1.5 flex items-center gap-2 text-xs font-medium text-brand-700 dark:text-brand-500">
        <span className="grid size-5 place-items-center rounded-full bg-brand-50 dark:bg-brand-700/25">✓</span>
        {meta.title}
        <span className="ml-auto text-base leading-none">{meta.icon}</span>
      </div>
      {item.result ? <Body tool={item.tool} r={item.result} /> : <p className="text-xs text-stone-400">Done.</p>}
    </div>
  )
}
