import { useState, type ReactNode } from 'react'
import { api } from '../api'
import { formatDateTime } from '../format'
import type { ChatItem } from '../lib/useSabiChat'
import { ResearchCard } from './ResearchCard'

type ToolItem = Extract<ChatItem, { kind: 'tool' }>

export const META: Record<string, { icon: string; title: string }> = {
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
  search_drive: { icon: '🗂️', title: 'Searched your Drive' },
  read_drive_file: { icon: '📖', title: 'Read your file' },
  edit_doc: { icon: '✍️', title: 'Google Doc updated' },
  edit_sheet: { icon: '✍️', title: 'Google Sheet updated' },
}

const FILE_APP: Record<string, string> = { doc: 'Google Docs', sheet: 'Google Sheets', slides: 'Google Slides' }
const item_app = (kind?: string) => FILE_APP[kind ?? 'doc'] ?? 'Google Drive'

const str = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : undefined)
const obj = (v: unknown) => (v && typeof v === 'object' ? (v as Record<string, unknown>) : {})
const arr = (v: unknown) => (Array.isArray(v) ? v : [])

/** Looks like a button; the whole card around it is the actual link (see ToolCard). */
function OpenLink({ href, children }: { href?: string; children: ReactNode }) {
  if (!href) return null
  return (
    <span className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white transition group-hover:bg-stone-700 dark:bg-white dark:text-stone-900 dark:group-hover:bg-stone-200">
      {children}
      <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
        <path d="M7 17L17 7M9 7h8v8" />
      </svg>
    </span>
  )
}

/** Where a successful card leads when clicked: the file, the event, or the saved digest. */
function cardHref(tool: string, r: Record<string, unknown> | undefined): string | undefined {
  if (!r) return undefined
  const u = str(r.url) ?? (tool === 'end_of_day_report' ? str(obj(r.doc).url) : undefined)
  return u && /^https:\/\//.test(u) ? u : undefined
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
            {r.rows != null
              ? Number(r.rows) > 0
                ? `${str(r.rows)} rows · `
                : 'Ready for entries · '
              : r.slides != null
                ? `${Math.max(1, Number(r.slides) - 1)} slides + title · `
                : ''}
            Saved in your Library and Google Drive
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
    case 'search_drive': {
      const files = arr(r.files).map(obj)
      if (!files.length) return <p className="text-xs text-stone-500 dark:text-stone-400">Nothing matched “{str(r.query)}”.</p>
      return (
        <ul className="space-y-1">
          {files.slice(0, 5).map((f) => (
            <li key={str(f.file_id)} className="flex items-center gap-2 text-[13px]">
              <span aria-hidden>{({ doc: '📄', sheet: '📊', slides: '📽️' } as Record<string, string>)[str(f.kind) ?? ''] ?? '📁'}</span>
              {str(f.url) ? (
                <a href={str(f.url)} target="_blank" rel="noreferrer" className="min-w-0 truncate font-medium hover:underline">
                  {str(f.name)}
                </a>
              ) : (
                <span className="min-w-0 truncate font-medium">{str(f.name)}</span>
              )}
            </li>
          ))}
          {files.length > 5 && <li className="text-xs text-stone-400">+{files.length - 5} more</li>}
        </ul>
      )
    }
    case 'read_drive_file':
      return (
        <>
          <p className="font-medium">{str(r.name)}</p>
          <p className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">{Number(r.chars).toLocaleString()} characters read</p>
          <OpenLink href={str(r.url)}>Open file</OpenLink>
        </>
      )
    case 'edit_doc':
    case 'edit_sheet':
      return (
        <>
          <p className="font-medium">{str(r.title)}</p>
          <p className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">
            {r.rows_added != null
              ? `${str(r.rows_added)} rows added`
              : r.cells_updated != null
                ? `${str(r.cells_updated)} cells updated`
                : ({ append: 'Text added at the end', replace: 'Wording replaced', rewrite: 'Rewritten' } as Record<string, string>)[str(r.mode) ?? ''] ?? 'Updated'}
            {' · '}Undo anytime from Version history
          </p>
          <OpenLink href={str(r.url)}>Open in {item_app(str(r.kind))}</OpenLink>
        </>
      )
    default:
      return r.count != null ? <p className="text-xs text-stone-500 dark:text-stone-400">{str(r.count)} found</p> : null
  }
}

function useConnectGoogle(calendar: boolean, drive = false) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const connect = async () => {
    if (busy) return
    setBusy(true)
    setErr(null)
    try {
      await api.connectGoogle({ calendar, drive })
    } catch (e) {
      setErr((e as Error).message)
      setBusy(false)
    }
  }
  return { busy, err, connect }
}

function ConnectGoogle({ calendar, drive = false, label, state }: { calendar: boolean; drive?: boolean; label?: string; state?: ReturnType<typeof useConnectGoogle> }) {
  const own = useConnectGoogle(calendar, drive)
  const { busy, err, connect } = state ?? own
  return (
    <div className="mt-3">
      <button
        onClick={(e) => {
          e.stopPropagation()
          void connect()
        }}
        disabled={busy}
        className="inline-flex items-center gap-2 rounded-full bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-stone-700 disabled:opacity-60 dark:bg-white dark:text-stone-900"
      >
        <GoogleG className="size-3.5" />
        {busy ? 'Opening Google…' : (label ?? (drive ? 'Let Sabi open your Drive files' : calendar ? 'Allow Google Calendar' : 'Connect Google'))}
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

export const PENDING: Record<string, string> = {
  create_doc: 'Writing your Google Doc…',
  create_sheet: 'Building your Google Sheet…',
  create_slides: 'Making your slides…',
  create_calendar_event: 'Adding it to your calendar…',
  send_email: 'Sending the email…',
  send_sms: 'Sending the text…',
  end_of_day_report: 'Putting your day together…',
  research: 'Starting the research…',
  search_drive: 'Looking through your Drive…',
  read_drive_file: 'Reading your file…',
  edit_doc: 'Updating your doc…',
  edit_sheet: 'Updating your sheet…',
  save_note: 'Saving it…',
  list_notes: 'Checking your notes…',
  track_application: 'Saving the application…',
  update_application_status: 'Updating the application…',
  get_activity_log: 'Checking activity…',
}

/** Shown from the moment Sabi starts a tool until its result arrives. */
export function PendingToolCard({ tool }: { tool: string }) {
  const meta = META[tool] ?? { icon: '🛠️', title: tool.replace(/_/g, ' ') }
  return (
    <div role="status" className="flex w-full max-w-sm items-center gap-3 rounded-2xl border border-stone-200 bg-white/80 px-4 py-3 text-sm shadow-sm dark:border-white/10 dark:bg-ink-900/70">
      <span className="size-4 shrink-0 animate-spin rounded-full border-2 border-brand-600 border-t-transparent" />
      <span className="flex-1 font-medium">{PENDING[tool] ?? `Working on ${meta.title.toLowerCase()}…`}</span>
      <span className="text-base leading-none">{meta.icon}</span>
    </div>
  )
}

export function ToolCard({ item }: { item: ToolItem }) {
  const meta = META[item.tool] ?? { icon: '🛠️', title: item.tool.replace(/_/g, ' ') }
  const needsGoogle = !item.ok && (item.needs === 'google' || item.needs === 'google_calendar' || item.needs === 'google_drive')
  const connect = useConnectGoogle(item.needs === 'google_calendar', item.needs === 'google_drive')
  if (item.tool === 'research' && item.ok) return <ResearchCard jobId={str(item.result?.job_id)} />
  if (!item.ok) {
    return (
      <div
        {...(needsGoogle ? { role: 'button', tabIndex: 0, onClick: () => void connect.connect(), onKeyDown: (e: React.KeyboardEvent) => e.key === 'Enter' && void connect.connect() } : {})}
        className={`w-full max-w-sm rounded-2xl border px-4 py-3 text-sm ${
          needsGoogle
            ? 'cursor-pointer border-stone-200 bg-white/80 transition hover:border-stone-300 hover:shadow-sm dark:border-white/10 dark:bg-ink-900/70'
            : 'border-red-200 bg-red-50 dark:border-red-900/60 dark:bg-red-950/40'
        }`}
      >
        <p className={`font-medium ${needsGoogle ? '' : 'text-red-800 dark:text-red-300'}`}>
          {meta.icon} {needsGoogle ? 'Google connection needed' : `${meta.title.replace(/ (sent|created|saved.*|tracked|updated)$/i, '')} didn’t go through`}
        </p>
        {item.error && <p className={`mt-1 text-xs ${needsGoogle ? 'text-stone-500' : 'text-red-700 dark:text-red-400'}`}>{item.error}</p>}
        {needsGoogle && <ConnectGoogle calendar={item.needs === 'google_calendar'} drive={item.needs === 'google_drive'} state={connect} />}
      </div>
    )
  }
  const href = cardHref(item.tool, item.result)
  const body = (
    <>
      <div className="mb-1.5 flex items-center gap-2 text-xs font-medium text-brand-700 dark:text-brand-500">
        <span className="grid size-5 place-items-center rounded-full bg-brand-50 dark:bg-brand-700/25">✓</span>
        {meta.title}
        <span className="ml-auto text-base leading-none">{meta.icon}</span>
      </div>
      {item.result ? <Body tool={item.tool} r={item.result} /> : <p className="text-xs text-stone-400">Done.</p>}
    </>
  )
  const cls = 'w-full max-w-sm rounded-2xl border border-stone-200 bg-white/80 px-4 py-3 text-sm shadow-sm dark:border-white/10 dark:bg-ink-900/70'
  // The whole card is the link when there's something to open (doc, sheet, slides, event, digest).
  return href ? (
    <a href={href} target="_blank" rel="noreferrer" className={`group block ${cls} transition hover:border-stone-300 hover:shadow-md dark:hover:border-stone-700`}>
      {body}
    </a>
  ) : (
    <div className={cls}>{body}</div>
  )
}
