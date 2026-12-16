import { useState } from 'react'
import { SUGGESTIONS } from '../lib/languages'

const HEADINGS = {
  morning: ['Good morning o', 'How your morning dey go?', 'Early bird! Wetin dey?'],
  afternoon: ['How far, how the day dey go?', 'Good afternoon o', 'Wetin dey happen today?'],
  evening: ['Good evening o', 'How day go?', 'Evening! Wetin we dey run?'],
}

export function EmptyState({ onPick }: { onPick: (text: string) => void }) {
  const [heading] = useState(() => {
    const h = new Date().getHours()
    const list = HEADINGS[h < 12 ? 'morning' : h < 17 ? 'afternoon' : 'evening']
    return list[Math.floor(Math.random() * list.length)]
  })
  return (
    <div className="flex flex-1 flex-col items-center justify-center py-10 text-center">
      <div className="relative">
        <div className="absolute inset-0 rounded-full bg-brand-500/30 blur-2xl" />
        <img src="/favicon.svg" alt="" className="relative size-16 rounded-2xl" />
      </div>
      <h1 className="mt-6 text-3xl font-semibold tracking-tight sm:text-4xl">{heading}</h1>
      <p className="mt-3 max-w-md text-stone-500 dark:text-stone-400">
        Type or talk in Pidgin, English, Yorùbá, Hausa or Igbo. I fit save notes, remind you, track your applications and send mail.
      </p>
      <div className="mt-8 grid w-full gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s.text}
            onClick={() => onPick(s.text)}
            className="group flex items-start gap-3 rounded-2xl border border-stone-200 bg-white p-3.5 text-left text-sm transition hover:border-brand-500/50 hover:shadow-sm dark:border-stone-800 dark:bg-stone-900 dark:hover:border-brand-500/50"
          >
            <span className="text-lg leading-none">{s.icon}</span>
            <span className="min-w-0">
              <span className="block text-stone-800 dark:text-stone-200">{s.text}</span>
              <span className="mt-1 block text-[11px] font-medium uppercase tracking-wide text-stone-400">{s.lang}</span>
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
