import { doc, onSnapshot, Timestamp } from 'firebase/firestore'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useChatActions } from '../lib/chatActions'
import { db } from '../lib/db'
import type { Product, ResearchJob } from '../types'
import { Markdown } from './Markdown'

const STALE_MS = 6 * 60 * 1000 // a job still "running" after this died with its server process

function toPlain(d: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(d)) out[k] = v instanceof Timestamp ? v.toDate().toISOString() : v
  return out
}

export function useResearchJob(uid: string | undefined, jobId: string | undefined) {
  const [job, setJob] = useState<ResearchJob | null>(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    if (!uid || !jobId) return
    return onSnapshot(
      doc(db, 'users', uid, 'research', jobId),
      (snap) => {
        if (!snap.exists()) return setMissing(true)
        const d = toPlain(snap.data())
        d.log = ((d.log as { at: unknown }[]) ?? []).map((e) => ({ ...e, at: e.at instanceof Timestamp ? e.at.toDate().toISOString() : e.at }))
        setJob({ id: snap.id, ...d } as ResearchJob)
      },
      () => setMissing(true),
    )
  }, [uid, jobId])
  return { job, missing }
}

export const naira = (n: number) => `₦${n.toLocaleString('en-NG', { maximumFractionDigits: 0 })}`

function Favicon({ site }: { site: string }) {
  const [ok, setOk] = useState(true)
  return ok ? (
    <img src={`https://www.google.com/s2/favicons?domain=${encodeURIComponent(site)}&sz=32`} alt="" className="size-4 rounded-sm" onError={() => setOk(false)} />
  ) : (
    <span className="grid size-4 place-items-center rounded-sm bg-stone-200 text-[9px] font-semibold uppercase text-stone-600 dark:bg-stone-700 dark:text-stone-300">{site[0]}</span>
  )
}

function StepIcon({ status }: { status: string }) {
  if (status === 'done') return <span className="grid size-4 shrink-0 place-items-center rounded-full bg-brand-600 text-[10px] text-white">✓</span>
  if (status === 'doing') return <span className="block size-4 shrink-0 animate-spin rounded-full border-2 border-brand-600 border-t-transparent" />
  if (status === 'skipped') return <span className="grid size-4 shrink-0 place-items-center rounded-full bg-stone-200 text-[10px] text-stone-500 dark:bg-stone-700">–</span>
  return <span className="block size-4 shrink-0 rounded-full border-2 border-stone-300 dark:border-stone-600" />
}

export function ProductCard({ p }: { p: Product }) {
  const [imgOk, setImgOk] = useState(!!p.imageUrl)
  return (
    <a
      href={p.url}
      target="_blank"
      rel="noreferrer noopener"
      aria-label={`${p.title}, ${p.priceNgn ? naira(p.priceNgn) : (p.priceText ?? '')} on ${p.store}`}
      className="group flex w-48 shrink-0 snap-start flex-col overflow-hidden rounded-2xl border border-stone-200 bg-white/80 transition hover:border-stone-300 hover:shadow-md dark:border-white/10 dark:bg-ink-900/70 dark:hover:border-stone-700"
    >
      <div className="grid aspect-square place-items-center bg-stone-50 dark:bg-stone-800/60">
        {imgOk ? (
          <img src={p.imageUrl!} alt="" loading="lazy" referrerPolicy="no-referrer" className="size-full object-contain p-2 transition group-hover:scale-[1.03]" onError={() => setImgOk(false)} />
        ) : (
          <span className="text-4xl" aria-hidden>
            🛍️
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <span className="w-fit rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium text-stone-600 dark:bg-stone-800 dark:text-stone-300">{p.store}</span>
        <p className="line-clamp-2 text-[13px] font-medium leading-snug" title={p.title}>
          {p.title}
        </p>
        <p className="text-sm font-semibold">{p.priceNgn ? naira(p.priceNgn) : (p.priceText ?? 'See price')}</p>
        {p.rating && <p className="text-[11px] text-amber-600">★ {p.rating.toFixed(1)}</p>}
        {p.note && <p className="line-clamp-2 text-[11px] text-stone-500 dark:text-stone-400">{p.note}</p>}
        <span className="mt-auto inline-flex items-center justify-center gap-1 rounded-full bg-stone-900 px-3 py-1.5 text-xs font-medium text-white transition group-hover:bg-stone-700 dark:bg-white dark:text-stone-900 dark:group-hover:bg-stone-200">
          Buy on {p.store}
          <svg viewBox="0 0 24 24" className="size-3" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
            <path d="M7 17L17 7M9 7h8v8" />
          </svg>
        </span>
      </div>
    </a>
  )
}

/** Live view of one research job: plan → activity → sources → products → choices → summary. */
export function ResearchCard({ jobId }: { jobId?: string }) {
  const actions = useChatActions()
  const { job, missing } = useResearchJob(actions?.uid, jobId)
  const sawRunning = useRef(false)
  const [showSources, setShowSources] = useState(false)
  const [showSteps, setShowSteps] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)
  const [cancelling, setCancelling] = useState(false)

  const stale = job?.status === 'running' && Date.now() - new Date(job.updatedAt).getTime() > STALE_MS
  const status = stale ? 'failed' : job?.status

  useEffect(() => {
    if (!job || !actions) return
    if (job.status === 'running') sawRunning.current = true
    actions.researchUpdate(job, sawRunning.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status, job?.updatedAt])

  if (missing) return <Shell title="Research" icon="🔎" sub="This research is no longer available." />
  if (!job) return <Shell title="Starting research…" icon="🔎" busy />

  const running = status === 'running'
  const started = job.plan.map((s, i) => ({ s, i })).filter(({ s }) => s.status !== 'todo')
  // Just planned, nothing marked yet: show the first step as the one in progress.
  const steps = running && started.length === 0 && job.plan.length ? [{ s: { ...job.plan[0], status: 'doing' as const }, i: 0 }] : started
  const last = [...job.log].reverse().find((e) => e.kind === 'search' || e.kind === 'read' || e.kind === 'finding')
  const title = running ? 'Researching…' : status === 'done' ? 'Research' : status === 'cancelled' ? 'Research stopped' : 'Research didn’t finish'

  return (
    <div className="w-full max-w-2xl overflow-hidden rounded-2xl border border-stone-200 bg-white/80 text-sm shadow-sm dark:border-white/10 dark:bg-ink-900/70">
      <div className="flex items-start gap-3 border-b border-stone-100 px-4 py-3 dark:border-white/10">
        <span className={`grid size-8 shrink-0 place-items-center rounded-full ${running ? 'bg-brand-50 dark:bg-brand-700/25' : 'bg-stone-100 dark:bg-stone-800'}`}>{running ? <span className="size-4 animate-spin rounded-full border-2 border-brand-600 border-t-transparent" /> : '🔎'}</span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-medium text-brand-700 dark:text-brand-500">{title}</p>
          <p className="font-medium leading-snug">{job.task}</p>
          {running && last && <p className="mt-1 truncate text-xs text-stone-500 dark:text-stone-400">{last.text}</p>}
        </div>
        {running && (
          <button
            onClick={async () => {
              setCancelling(true)
              await api.cancelResearch(job.id).catch(() => setCancelling(false))
            }}
            disabled={cancelling || job.cancelRequested}
            className="shrink-0 rounded-full px-3 py-1 text-xs text-stone-500 transition hover:bg-stone-100 hover:text-red-600 disabled:opacity-50 dark:hover:bg-stone-800"
          >
            {cancelling || job.cancelRequested ? 'Stopping…' : 'Stop'}
          </button>
        )}
      </div>

      {/* Steps: collapsed to one line by default (the current step, or "N steps"); tap to expand.
          Only finished and in-progress steps are ever listed; upcoming ones stay hidden. */}
      {steps.length > 0 && (
        <div className="px-4 py-2.5">
          <button onClick={() => setShowSteps((v) => !v)} aria-expanded={showSteps} className="flex w-full items-center gap-2.5 text-left">
            <span className="flex shrink-0">
              <StepIcon status={running ? 'doing' : 'done'} />
            </span>
            <span className="min-w-0 flex-1 truncate text-stone-600 dark:text-stone-300">
              {running
                ? (steps.find(({ s }) => s.status === 'doing')?.s.text ?? steps[steps.length - 1].s.text)
                : `${steps.length} step${steps.length === 1 ? '' : 's'} done`}
            </span>
            <span className="shrink-0 text-xs text-stone-400">{showSteps ? '▴' : '▾'}</span>
          </button>
          {showSteps && (
            <ol className="mt-2 space-y-2 border-l border-stone-200 pl-3 dark:border-stone-700">
              {steps.map(({ s, i }) => (
                <li key={i} className="flex gap-2.5">
                  <span className="mt-0.5 flex shrink-0">
                    <StepIcon status={!running && s.status === 'doing' ? 'done' : s.status} />
                  </span>
                  <div className="min-w-0">
                    <p>{s.text}</p>
                    {s.finding && <p className="text-xs text-stone-500 dark:text-stone-400">{s.finding}</p>}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      {job.sources.length > 0 && (
        <div className="px-4 pb-3">
          <button onClick={() => setShowSources((v) => !v)} className="flex items-center gap-2 text-xs text-stone-500 hover:text-stone-800 dark:text-stone-400 dark:hover:text-stone-200">
            <span className="flex -space-x-1">
              {[...new Set(job.sources.map((s) => s.site))].slice(0, 5).map((site) => (
                <span key={site} className="rounded-sm ring-2 ring-white dark:ring-stone-900">
                  <Favicon site={site} />
                </span>
              ))}
            </span>
            {job.sources.length} source{job.sources.length === 1 ? '' : 's'} {showSources ? '▴' : '▾'}
          </button>
          {showSources && (
            <ul className="mt-2 space-y-1">
              {job.sources.map((s) => (
                <li key={s.url}>
                  <a href={s.url} target="_blank" rel="noreferrer noopener" className="flex items-center gap-2 text-xs hover:underline">
                    <Favicon site={s.site} />
                    <span className="truncate">{s.title}</span>
                    <span className="shrink-0 text-stone-400">{s.site}</span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {job.products.length > 0 && (
        <div className="flex snap-x gap-3 overflow-x-auto border-t border-stone-100 bg-stone-50/60 px-4 py-3 dark:border-white/10 dark:bg-stone-950/40">
          {job.products.map((p) => (
            <ProductCard key={p.url} p={p} />
          ))}
        </div>
      )}

      {job.summary && status === 'done' && (
        <div className="border-t border-stone-100 px-4 py-3 leading-relaxed dark:border-white/10">
          <Markdown text={job.summary} />
        </div>
      )}

      {job.choices && status === 'done' && (
        <div className="border-t border-stone-100 px-4 py-3 dark:border-white/10">
          <p className="mb-2 text-xs font-medium text-stone-600 dark:text-stone-300">{job.choices.question}</p>
          <div className="flex flex-wrap gap-2">
            {job.choices.options.map((o) => (
              <button
                key={o}
                disabled={!!picked}
                onClick={() => {
                  setPicked(o)
                  actions?.send(o)
                }}
                className={`rounded-full border px-3 py-1.5 text-xs font-medium transition disabled:cursor-default ${
                  picked === o
                    ? 'border-brand-600 bg-brand-600 text-white'
                    : 'border-stone-300 hover:border-brand-600 hover:text-brand-700 disabled:opacity-50 dark:border-stone-700 dark:hover:text-brand-500'
                }`}
              >
                {o}
              </button>
            ))}
          </div>
        </div>
      )}

      {(status === 'failed' || status === 'cancelled') && (
        <p className="border-t border-stone-100 px-4 py-3 text-xs text-stone-500 dark:border-white/10 dark:text-stone-400">
          {stale ? 'This research stopped unexpectedly. Ask again to retry.' : status === 'cancelled' ? 'You stopped this research.' : job.error}
        </p>
      )}
    </div>
  )
}

function Shell({ title, icon, sub, busy }: { title: string; icon: string; sub?: string; busy?: boolean }) {
  return (
    <div className="flex w-full max-w-sm items-center gap-3 rounded-2xl border border-stone-200 bg-white/80 px-4 py-3 text-sm dark:border-white/10 dark:bg-ink-900/70">
      {busy ? <span className="size-4 animate-spin rounded-full border-2 border-brand-600 border-t-transparent" /> : <span>{icon}</span>}
      <div>
        <p className="font-medium">{title}</p>
        {sub && <p className="text-xs text-stone-500">{sub}</p>}
      </div>
    </div>
  )
}
