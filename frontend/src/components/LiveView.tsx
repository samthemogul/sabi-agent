import { useEffect, useMemo, useRef, useState } from 'react'
import type { Camera } from '../lib/useCamera'
import type { SabiChat } from '../lib/useSabiChat'
import type { ChatItem } from '../lib/chats'
import { useResearchJob } from './ResearchCard'
import { META, PENDING } from './ToolCard'

/**
 * Live video call with Sabi: the camera fills the screen and you just talk. While you speak, the
 * app keeps the last second or two of video uploaded; when your question needs eyes, Sabi looks.
 */
export function LiveView({ chat, camera, uid }: { chat: SabiChat; camera: Camera; uid: string }) {
  const [since] = useState(() => Date.now())
  const ring = useRef<HTMLDivElement>(null)
  const connected = chat.status === 'connected'

  // Captions: the latest thing each side said during this call.
  const { you, sabi } = useMemo(() => {
    let you: string | null = null
    let sabi: string | null = null
    for (const i of chat.items) {
      if (i.kind !== 'text' || (i.createdAt && i.createdAt.getTime() < since - 1000)) continue
      if (i.role === 'user') you = i.text
      else sabi = i.text
    }
    return { you, sabi }
  }, [chat.items, since])

  // Glow driven by who's talking.
  useEffect(() => {
    let raf = 0
    let level = 0
    const loop = () => {
      let v = 0
      try {
        v = chat.isSpeaking ? chat.getOutputVolume() : chat.getInputVolume()
      } catch {
        /* not connected yet */
      }
      level = level * 0.75 + Math.min(1, v * 2.5) * 0.25
      if (ring.current) {
        ring.current.style.opacity = String(0.25 + level * 0.75)
        ring.current.style.transform = `scale(${1 + level * 0.35})`
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [chat])

  // The latest action Sabi took during this call (running or finished), shown as a card.
  const action = useMemo(() => {
    for (let k = chat.items.length - 1; k >= 0; k--) {
      const i = chat.items[k]
      if ((i.kind === 'pending' || i.kind === 'tool') && (!i.createdAt || i.createdAt.getTime() >= since - 1000)) return i
    }
    return undefined
  }, [chat.items, since])
  const [dismissed, setDismissed] = useState<string | null>(null)

  /** Close the camera (the voice call carries on) and show that action in the chat. */
  const openInChat = (callId: string) => {
    chat.stopLive(false)
    window.setTimeout(() => {
      const el = document.querySelector<HTMLElement>(`[data-call-id="${CSS.escape(callId)}"]`)
      if (!el) return
      el.scrollIntoView({ behavior: 'smooth', block: 'center' })
      el.classList.add('flash-in')
      window.setTimeout(() => el.classList.remove('flash-in'), 2500)
    }, 350)
  }
  const status = !connected ? 'Connecting…' : chat.isSpeaking ? 'Sabi dey talk' : chat.isMuted ? 'Mic muted' : 'Sabi dey watch & listen'

  return (
    <div className="fixed inset-0 z-50 bg-black text-white" role="dialog" aria-label="Live video with Sabi">
      <video
        ref={camera.attach}
        autoPlay
        playsInline
        muted
        aria-label="Your camera"
        className={`absolute inset-0 size-full object-cover ${camera.facing === 'user' ? '-scale-x-100' : ''}`}
      />

      {/* Top: status + close */}
      <div className="absolute inset-x-0 top-0 flex items-center justify-between bg-gradient-to-b from-black/60 to-transparent px-4 pb-8 pt-[max(env(safe-area-inset-top),1rem)]">
        <span className="flex items-center gap-2 rounded-full bg-black/45 px-3 py-1.5 text-xs font-medium backdrop-blur">
          <span className={`size-2 rounded-full ${connected ? 'animate-pulse bg-red-500' : 'bg-stone-400'}`} />
          Live · {status}
        </span>
        <button onClick={() => chat.stopLive()} aria-label="Close live video" className="grid size-10 place-items-center rounded-full bg-black/45 backdrop-blur hover:bg-black/65">
          <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>

      {/* What Sabi is doing (or just did): tap to see it in the chat */}
      {action && dismissed !== action.id && (
        <div className="absolute inset-x-0 top-[calc(max(env(safe-area-inset-top),1rem)+3.5rem)] flex justify-center px-4">
          <LiveActionCard uid={uid} item={action} onOpen={openInChat} onDismiss={() => setDismissed(action.id)} />
        </div>
      )}

      {/* Bottom: captions + controls */}
      <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/50 to-transparent px-4 pb-[max(env(safe-area-inset-bottom),1.25rem)] pt-16">
        <div className="mx-auto max-w-xl space-y-2 text-center" aria-live="polite">
          {you && <p className="line-clamp-2 text-sm text-white/70">{you}</p>}
          {sabi && <p className="line-clamp-4 text-lg font-medium leading-snug drop-shadow">{sabi.replace(/[*_#`|>]/g, '')}</p>}
        </div>

        <div className="mx-auto mt-6 flex max-w-xs items-center justify-between">
          <Round label={camera.canFlip ? 'Switch camera' : 'Only one camera'} onClick={camera.flip} disabled={!camera.canFlip}>
            <path d="M3 7h3l2-3h8l2 3h3v12H3z" />
            <path d="M9 13a3 3 0 0 1 5.2-2M15 13a3 3 0 0 1-5.2 2M14 9.5V11h-1.5M10 16.5V15h1.5" />
          </Round>

          <div className="relative grid size-20 place-items-center">
            <div ref={ring} className="absolute inset-0 rounded-full bg-brand-500/60 blur-md" />
            <div className="orb absolute inset-2" aria-hidden />
            <img src="/favicon.svg" alt="" className="relative size-10 rounded-xl ring-2 ring-white/70" />
          </div>

          <Round label={chat.isMuted ? 'Unmute mic' : 'Mute mic'} onClick={() => chat.setMuted(!chat.isMuted)} active={chat.isMuted}>
            <rect x="9" y="3" width="6" height="11" rx="3" />
            <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            {chat.isMuted && <path d="M4 4l16 16" />}
          </Round>
        </div>

        <div className="mt-5 flex justify-center">
          <button
            onClick={() => chat.stopLive()}
            className="rounded-full bg-red-600 px-8 py-3 text-sm font-semibold shadow-lg transition hover:bg-red-500"
          >
            End
          </button>
        </div>
      </div>
    </div>
  )
}

function Round({ label, onClick, children, disabled, active }: { label: string; onClick: () => void; children: React.ReactNode; disabled?: boolean; active?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className={`grid size-12 place-items-center rounded-full backdrop-blur transition disabled:opacity-30 ${active ? 'bg-white/80 text-stone-900' : 'bg-white/15 hover:bg-white/25'}`}
    >
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        {children}
      </svg>
    </button>
  )
}

type ActionItem = Extract<ChatItem, { kind: 'pending' } | { kind: 'tool' }>

const text = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : undefined)

/** Glass card over the video: what Sabi is doing (with research steps), then the result. */
function LiveActionCard({ uid, item, onOpen, onDismiss }: { uid: string; item: ActionItem; onOpen: (callId: string) => void; onDismiss: () => void }) {
  const meta = META[item.tool] ?? { icon: '🛠️', title: item.tool.replace(/_/g, ' ') }
  const callId = item.kind === 'tool' ? item.callId : item.id.replace(/^pending-/, '')
  const jobId = item.kind === 'tool' && item.tool === 'research' ? text(item.result?.job_id) : undefined
  const { job } = useResearchJob(uid, jobId)

  let busy = item.kind === 'pending'
  let failed = item.kind === 'tool' && !item.ok
  let title = item.kind === 'pending' ? (PENDING[item.tool] ?? `Working on ${meta.title.toLowerCase()}…`) : failed ? `${meta.title} didn’t go through` : meta.title
  let detail: string | undefined
  if (item.kind === 'tool' && item.ok) {
    const r = item.result ?? {}
    detail = text(r.title) ?? text(r.name) ?? text(r.subject) ?? text(r.text) ?? text(r.to)
  }
  if (item.kind === 'tool' && !item.ok) detail = item.error
  if (jobId) {
    const step = job?.plan.find((p) => p.status === 'doing') ?? [...(job?.plan ?? [])].reverse().find((p) => p.status === 'done')
    busy = !job || job.status === 'running'
    failed = job?.status === 'failed' || job?.status === 'cancelled'
    title = busy ? 'Researching…' : failed ? 'Research didn’t finish' : `Research done${job?.products.length ? ` · ${job.products.length} products` : ''}`
    detail = busy ? (step?.text ?? job?.task) : (job?.task ?? text(item.kind === 'tool' ? item.result?.task : undefined))
  }

  return (
    <div className="w-full max-w-sm rounded-2xl border border-white/15 bg-black/55 text-left shadow-2xl backdrop-blur-xl">
      <div className="flex items-start gap-3 p-3">
        <button onClick={() => onOpen(callId)} className="flex min-w-0 flex-1 items-start gap-3 text-left" aria-label={`${title}. Open in chat`}>
          <span className={`grid size-9 shrink-0 place-items-center rounded-xl text-lg ${failed ? 'bg-red-500/25' : 'bg-brand-500/25'}`}>
            {busy ? <span className="size-4 animate-spin rounded-full border-2 border-brand-100 border-t-transparent" /> : failed ? '✗' : meta.icon}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold">{title}</span>
            {detail && <span className="mt-0.5 line-clamp-2 block text-xs text-white/75">{detail}</span>}
            <span className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium text-brand-100">
              {busy ? 'Watch it in the chat' : 'See it in the chat'} →
            </span>
          </span>
        </button>
        <button onClick={onDismiss} aria-label="Hide" className="-m-1 grid size-7 shrink-0 place-items-center rounded-full text-white/60 hover:bg-white/10 hover:text-white">
          <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </div>
    </div>
  )
}
