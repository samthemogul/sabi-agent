import { useEffect, useRef } from 'react'
import type { SabiChat } from '../lib/useSabiChat'

/** In-chat voice mode: a live orb driven by mic / speaker volume, plus mute and end. */
export function VoiceBar({ chat }: { chat: SabiChat }) {
  const orb = useRef<HTMLDivElement>(null)
  const connected = chat.status === 'connected'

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
      level = level * 0.7 + Math.min(1, v * 2.5) * 0.3
      if (orb.current) orb.current.style.transform = `scale(${1 + level * 0.45})`
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [chat])

  const label = !connected ? 'Connecting…' : chat.isSpeaking ? 'Sabi dey talk…' : chat.isMuted ? 'Mic muted' : 'Sabi dey listen…'

  return (
    <div className="flex items-center gap-4 rounded-[28px] bg-stone-900 px-4 py-3 text-white dark:bg-stone-800">
      <div className="relative grid size-11 place-items-center">
        <div
          ref={orb}
          className={`size-9 rounded-full transition-colors duration-300 ${
            chat.isSpeaking ? 'bg-gradient-to-br from-brand-500 to-emerald-300' : 'bg-gradient-to-br from-sky-400 to-brand-500'
          } ${connected ? '' : 'animate-pulse opacity-60'}`}
        />
      </div>
      <div className="min-w-0 flex-1">
        <p className="font-medium">{label}</p>
        <p className="text-xs text-white/60">Talk naturally. Interrupt any time.</p>
      </div>
      <button
        onClick={() => chat.setMuted(!chat.isMuted)}
        aria-label={chat.isMuted ? 'Unmute' : 'Mute'}
        className={`grid size-10 place-items-center rounded-full transition ${chat.isMuted ? 'bg-white/80 text-stone-900' : 'bg-white/10 hover:bg-white/20'}`}
      >
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
          {chat.isMuted && <path d="M4 4l16 16" />}
        </svg>
      </button>
      <button onClick={chat.stopVoice} aria-label="End voice" className="grid size-10 place-items-center rounded-full bg-red-600 transition hover:bg-red-700">
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </div>
  )
}
