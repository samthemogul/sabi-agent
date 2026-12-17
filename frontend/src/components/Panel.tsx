import type { ReactNode } from 'react'

export function Panel({ title, count, hint, children }: { title: string; count: number; hint?: string; children: ReactNode }) {
  return (
    <section className="flex min-h-0 flex-col rounded-2xl border border-stone-200 bg-white/80 shadow-sm dark:border-white/10 dark:bg-ink-900/70">
      <header className="flex items-baseline justify-between gap-3 border-b border-stone-100 px-4 py-3 dark:border-white/10">
        <h2 className="text-sm font-semibold tracking-tight">
          {title} <span className="ml-1 font-normal text-stone-400">{count}</span>
        </h2>
        {hint && <p className="truncate text-xs text-stone-400">{hint}</p>}
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto p-3">{children}</div>
    </section>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-2 py-8 text-center text-sm text-stone-400">{children}</p>
}
