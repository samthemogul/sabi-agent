import { useRef, useState, type KeyboardEvent } from 'react'
import type { Camera } from '../lib/useCamera'
import type { SabiChat } from '../lib/useSabiChat'
import { VoiceBar } from './VoiceBar'

export function Composer({ chat, camera }: { chat: SabiChat; camera: Camera }) {
  const [text, setText] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)
  const voice = chat.mode === 'voice'

  function submit() {
    if (!text.trim()) return
    chat.send(text)
    setText('')
    requestAnimationFrame(() => {
      if (ref.current) ref.current.style.height = 'auto'
    })
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <div className="space-y-2">
      {camera.error && (
        <p className="text-center text-xs text-red-600" role="alert">
          {camera.error}
        </p>
      )}
      {voice && <VoiceBar chat={chat} />}
      <div className="flex items-end gap-2 rounded-[28px] border border-stone-200 bg-white p-2 pl-5 shadow-lg shadow-stone-900/5 focus-within:border-brand-500/60 dark:border-stone-800 dark:bg-stone-900">
        <textarea
          ref={ref}
          rows={1}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            e.target.style.height = 'auto'
            e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`
          }}
          onKeyDown={onKey}
          placeholder={voice ? 'You fit type too…' : 'Ask Sabi anything…'}
          aria-label="Message Sabi"
          className="max-h-40 flex-1 resize-none bg-transparent py-2.5 text-[15px] outline-none placeholder:text-stone-400"
        />
        {text.trim() ? (
          <button onClick={submit} aria-label="Send" className="grid size-11 shrink-0 place-items-center rounded-full bg-brand-600 text-white transition hover:bg-brand-700">
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 19V5M5 12l7-7 7 7" />
            </svg>
          </button>
        ) : (
          !voice && (
            <>
            <button
              onClick={() => {
                navigator.vibrate?.(12)
                void chat.startLive()
              }}
              aria-label="Live video with Sabi"
              title="Live video: show Sabi wetin dey around you"
              className="grid size-11 shrink-0 place-items-center rounded-full text-stone-600 transition hover:bg-stone-100 hover:text-stone-900 dark:text-stone-300 dark:hover:bg-stone-800 dark:hover:text-white"
            >
              <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M15 10l5-3v10l-5-3z" />
                <rect x="3" y="6" width="12" height="12" rx="2.5" />
              </svg>
            </button>
            <button
              onClick={() => {
                navigator.vibrate?.(12)
                void chat.startVoice()
              }}
              aria-label="Talk to Sabi"
              className="grid size-11 shrink-0 place-items-center rounded-full bg-stone-900 text-white transition hover:bg-stone-700 dark:bg-white dark:text-stone-900 dark:hover:bg-stone-200"
            >
              <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <rect x="9" y="3" width="6" height="11" rx="3" />
                <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
              </svg>
            </button>
            </>
          )
        )}
      </div>
    </div>
  )
}
