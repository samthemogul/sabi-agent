import { useEffect, useMemo, useRef, useState } from 'react'
import type { Camera } from '../lib/useCamera'
import type { SabiChat } from '../lib/useSabiChat'
import { PENDING } from './ToolCard'

/**
 * Live video call with Sabi: the camera fills the screen and you just talk. While you speak, the
 * app keeps the last second or two of video uploaded; when your question needs eyes, Sabi looks.
 */
export function LiveView({ chat, camera }: { chat: SabiChat; camera: Camera }) {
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

  const working = [...chat.items].reverse().find((i) => i.kind === 'pending')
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

      {/* Bottom: captions + controls */}
      <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/85 via-black/50 to-transparent px-4 pb-[max(env(safe-area-inset-bottom),1.25rem)] pt-16">
        <div className="mx-auto max-w-xl space-y-2 text-center" aria-live="polite">
          {working?.kind === 'pending' && (
            <p className="mx-auto flex w-fit items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-xs font-medium backdrop-blur">
              <span className="size-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
              {PENDING[working.tool] ?? 'Working on it…'}
            </p>
          )}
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
            <img src="/favicon.svg" alt="" className="relative size-14 rounded-full ring-2 ring-white/70" />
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
      className={`grid size-12 place-items-center rounded-full backdrop-blur transition disabled:opacity-30 ${active ? 'bg-white text-stone-900' : 'bg-white/15 hover:bg-white/25'}`}
    >
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        {children}
      </svg>
    </button>
  )
}
