import type { ReactNode } from 'react'

export function Panel({ title, count, hint, children }: { title: string; count: number; hint?: string; children: ReactNode }) {
  return (
    <section className="flex min-h-0 flex-col rounded-2xl border border-stone-200 bg-white shadow-sm dark:border-stone-800 dark:bg-stone-900">
      <header className="flex items-baseline justify-between gap-3 border-b border-stone-100 px-4 py-3 dark:border-stone-800">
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

export function ExampleBadge() {
  return (
    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
      Example
    </span>
  )
}
