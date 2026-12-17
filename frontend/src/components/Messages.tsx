import { useEffect, useRef } from 'react'
import type { ChatItem } from '../lib/useSabiChat'
import { Markdown } from './Markdown'
import { PendingToolCard, ToolCard } from './ToolCard'

export function Messages({ items, waiting }: { items: ChatItem[]; waiting: boolean }) {
  const end = useRef<HTMLDivElement>(null)
  const last = items[items.length - 1]
  const streamingLen = last?.kind === 'text' && last.streaming ? last.text.length : 0
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [items.length, waiting])
  // Follow a streaming reply as it grows, but only if the user is already near the bottom.
  useEffect(() => {
    if (!streamingLen) return
    const nearBottom = window.innerHeight + window.scrollY >= document.body.scrollHeight - 160
    const scroller = end.current?.closest('[data-scroll]') as HTMLElement | null
    const nearInner = scroller ? scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 160 : nearBottom
    if (nearInner) end.current?.scrollIntoView({ block: 'end' })
  }, [streamingLen])

  // Older chats may hold two cards for one research job (before tools were idempotent): show it once.
  const seenJobs = new Set<string>()
  return (
    <div className="space-y-3 py-6">
      {items.map((item) => {
        if (item.kind === 'tool' && item.tool === 'research' && typeof item.result?.job_id === 'string') {
          if (seenJobs.has(item.result.job_id)) return null
          seenJobs.add(item.result.job_id)
        }
        if (item.kind === 'notice') {
          return (
            <p key={item.id} className={`text-center text-xs ${item.tone === 'error' ? 'text-red-600 dark:text-red-400' : 'text-stone-400'}`}>
              {item.text}
            </p>
          )
        }
        if (item.kind === 'tool' && item.tool === 'look_at_camera') return null // saved by older builds
        if (item.kind === 'pending') {
          return (
            <div key={item.id} data-call-id={item.id.replace(/^pending-/, '')} className="flex min-w-0 scroll-mt-24 sm:pl-10">
              <PendingToolCard tool={item.tool} />
            </div>
          )
        }
        if (item.kind === 'tool') {
          return (
            <div key={item.id} data-call-id={item.callId} className="flex min-w-0 scroll-mt-24 sm:pl-10">
              <ToolCard item={item} />
            </div>
          )
        }
        const mine = item.role === 'user'
        return (
          <div key={item.id} className={`flex items-end gap-2 ${mine ? 'justify-end' : ''}`}>
            {!mine && <Avatar />}
            <div
              className={`max-w-[85%] min-w-0 break-words rounded-3xl px-4 py-2.5 leading-relaxed ${mine ? 'whitespace-pre-wrap' : ''} ${
                mine
                  ? 'brand-grad rounded-br-lg shadow-[0_6px_24px_-10px_rgb(18_160_92/0.7)]'
                  : 'rounded-bl-lg bg-white/80 text-stone-900 shadow-sm ring-1 ring-stone-200/70 dark:bg-ink-900/70 dark:text-stone-100 dark:ring-white/10'
              }`}
            >
              {mine ? item.text : <Markdown text={item.text} />}
              {item.streaming && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-stone-400 align-text-bottom" aria-hidden />}
            </div>
          </div>
        )
      })}
      {waiting && last?.kind !== 'pending' && (
        <div className="flex items-end gap-2">
          <Avatar />
          <div className="flex gap-1 rounded-3xl rounded-bl-lg bg-white/80 px-4 py-3.5 shadow-sm ring-1 ring-stone-200/70 dark:bg-ink-900/70 dark:ring-white/10" aria-label="Sabi is typing">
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
