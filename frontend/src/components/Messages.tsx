import { useEffect, useRef } from 'react'
import type { ChatItem } from '../lib/useSabiChat'
import { ToolCard } from './ToolCard'

export function Messages({ items, waiting }: { items: ChatItem[]; waiting: boolean }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [items.length, waiting])

  return (
    <div className="space-y-3 py-6">
      {items.map((item) => {
        if (item.kind === 'notice') {
          return (
            <p key={item.id} className={`text-center text-xs ${item.tone === 'error' ? 'text-red-600 dark:text-red-400' : 'text-stone-400'}`}>
              {item.text}
            </p>
          )
        }
        if (item.kind === 'tool') {
          return (
            <div key={item.id} className="flex pl-10">
              <ToolCard item={item} />
            </div>
          )
        }
        const mine = item.role === 'user'
        return (
          <div key={item.id} className={`flex items-end gap-2 ${mine ? 'justify-end' : ''}`}>
            {!mine && <Avatar />}
            <div
              className={`max-w-[80%] whitespace-pre-wrap rounded-3xl px-4 py-2.5 leading-relaxed ${
                mine
                  ? 'rounded-br-lg bg-brand-600 text-white'
                  : 'rounded-bl-lg bg-white text-stone-900 shadow-sm ring-1 ring-stone-200/70 dark:bg-stone-900 dark:text-stone-100 dark:ring-stone-800'
              }`}
            >
              {item.text}
              {item.via === 'voice' && (
                <span className={`ml-2 align-middle text-[10px] ${mine ? 'text-white/70' : 'text-stone-400'}`} title="Spoken">
                  🎙
                </span>
              )}
            </div>
          </div>
        )
      })}
      {waiting && (
        <div className="flex items-end gap-2">
          <Avatar />
          <div className="flex gap-1 rounded-3xl rounded-bl-lg bg-white px-4 py-3.5 shadow-sm ring-1 ring-stone-200/70 dark:bg-stone-900 dark:ring-stone-800" aria-label="Sabi is typing">
            {[0, 150, 300].map((d) => (
              <span key={d} className="size-1.5 animate-bounce rounded-full bg-stone-400" style={{ animationDelay: `${d}ms` }} />
            ))}
          </div>
        </div>
      )}
      <div ref={end} />
    </div>
  )
}

export function Avatar({ size = 'size-8' }: { size?: string }) {
  return <img src="/favicon.svg" alt="Sabi" className={`${size} shrink-0 rounded-full`} />
}
