import { useEffect, useState } from 'react'
import { useAuth } from '../lib/auth'

export function SignIn({ onIntent }: { onIntent?: () => void }) {
  const { signIn } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Fetch the chat app once the page is idle, unless the user is saving data (then on tap).
  useEffect(() => {
    if (!onIntent) return
    const conn = (navigator as { connection?: { saveData?: boolean; effectiveType?: string } }).connection
    if (conn?.saveData || conn?.effectiveType === '2g' || conn?.effectiveType === 'slow-2g') return
    let idle = 0
    const t = window.setTimeout(() => {
      idle = window.requestIdleCallback ? window.requestIdleCallback(onIntent, { timeout: 5000 }) : window.setTimeout(onIntent, 0)
    }, 3500)
    return () => {
      window.clearTimeout(t)
      if (idle && window.cancelIdleCallback) window.cancelIdleCallback(idle)
    }
  }, [onIntent])

  async function go() {
    onIntent?.()
    setBusy(true)
    setError(null)
    try {
      await signIn()
    } catch (e) {
      const msg = (e as Error).message
      if (!msg.includes('popup-closed')) setError('Sign-in didn’t work. Try again?')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <div className="relative">
        <div className="absolute inset-0 rounded-full bg-brand-500/30 blur-2xl" />
        <img src="/favicon.svg" alt="" className="relative size-20 rounded-3xl" />
      </div>
      <h1 className="mt-8 text-4xl font-semibold tracking-tight">Sabi</h1>
      <p className="mt-2 text-lg text-brand-600 dark:text-brand-500">Talk am, Sabi go do am.</p>
      <p className="mt-4 max-w-sm text-stone-500 dark:text-stone-400">
        Your assistant for notes, reminders, applications and everyday hustle. In Pidgin, English, Yorùbá, Hausa or Igbo.
      </p>
      <button
        onClick={go}
        disabled={busy}
        className="mt-10 flex cursor-pointer items-center gap-3 rounded-full bg-stone-900 px-6 py-3 font-medium text-white shadow-sm transition hover:bg-stone-800 hover:shadow-md disabled:cursor-wait disabled:opacity-60 dark:bg-white/10 dark:ring-1 dark:ring-white/15 dark:hover:bg-white/15"
      >
        <svg viewBox="0 0 48 48" className="size-5" aria-hidden>
          <path fill="currentColor" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
          <path fill="currentColor" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
          <path fill="currentColor" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
          <path fill="currentColor" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
        </svg>
        {busy ? 'Signing in…' : 'Continue with Google'}
      </button>
      {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
      <p className="mt-10 max-w-xs text-xs text-stone-400">Your chats and records are private to your account.</p>
      <p className="mt-2 text-xs text-stone-400">
        <a href="/about" className="hover:text-stone-600 hover:underline dark:hover:text-stone-200">About</a>
        {' · '}
        <a href="/privacy" className="hover:text-stone-600 hover:underline dark:hover:text-stone-200">Privacy</a>
        {' · '}
        <a href="/terms" className="hover:text-stone-600 hover:underline dark:hover:text-stone-200">Terms</a>
      </p>
    </div>
  )
}
