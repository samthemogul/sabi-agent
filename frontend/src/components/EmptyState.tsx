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
      <div className="relative grid size-20 place-items-center">
        <div className="orb absolute inset-0" aria-hidden />
        <img src="/favicon.svg" alt="" className="relative size-10 rounded-xl ring-2 ring-white/60" />
      </div>
      <h1 className="font-display text-grad mt-6 text-3xl font-bold sm:text-4xl">{heading}</h1>
      <p className="mt-3 max-w-md text-stone-500 dark:text-stone-400">
        Type, talk, or show me with your camera, in Pidgin, English, Yorùbá, Hausa or Igbo. I fit research, write docs, remind you and plenty more.
      </p>
      <div className="mt-8 grid w-full gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s.text}
            onClick={() => onPick(s.text)}
            className="group flex items-start gap-3 rounded-2xl border border-stone-200 bg-white/70 p-3.5 text-left text-sm backdrop-blur transition hover:-translate-y-0.5 hover:border-brand-500/50 hover:glow dark:border-white/10 dark:bg-ink-900/60 dark:hover:border-brand-500/50"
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
