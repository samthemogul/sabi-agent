import { useEffect, useState } from 'react'
import { useAuth } from '../lib/auth'

/** A helpful message for the failures we know, always with the code so a report can be traced. */
function describeError(e: unknown): string {
  const { code, message } = e as { code?: string; message?: string }
  const help: Record<string, string> = {
    'auth/popup-blocked': 'Your browser blocked the Google window. Allow pop-ups for this site, then try again.',
    'auth/popup-closed-by-user': 'The Google window closed before sign-in finished. Try again?',
    'auth/unauthorized-domain': `Sign-in isn’t allowed from ${window.location.hostname}.`,
    'auth/network-request-failed': 'Couldn’t reach Google. Check your network or ad blocker, then try again.',
    'auth/operation-not-supported-in-this-environment': 'This browser can’t do Google sign-in. Open Sabi in Chrome or Safari.',
    'auth/web-storage-unsupported': 'Your browser is blocking storage. Allow cookies for this site, then try again.',
  }
  const text = (code && help[code]) || 'Sign-in didn’t work. Try again?'
  return `${text} (${code ?? message ?? 'unknown error'})`
}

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
      console.error('Google sign-in failed', e)
      setError(describeError(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <div className="relative grid size-28 place-items-center">
        <div className="orb absolute inset-0" aria-hidden />
        <img src="/favicon.svg" alt="" className="relative size-14 rounded-2xl ring-2 ring-white/60" />
      </div>
      <h1 className="font-display text-grad mt-8 text-5xl font-bold">Sabi</h1>
      <p className="font-display mt-2 text-xl text-stone-700 dark:text-stone-200">Talk am, Sabi go do am.</p>
      <p className="mt-4 max-w-sm text-stone-500 dark:text-stone-400">
        Your AI for the everyday hustle: notes and reminders, research, Google Docs, live video and more. In Pidgin, English, Yorùbá, Hausa or Igbo.
      </p>
      <div className="mt-5 flex flex-wrap justify-center gap-1.5 text-[11px] font-medium">
        {['Pidgin', 'English', 'Yorùbá', 'Hausa', 'Igbo'].map((l) => (
          <span key={l} className="rounded-full border border-brand-600/25 bg-brand-50/70 px-2.5 py-1 text-brand-700 dark:border-brand-500/30 dark:bg-brand-500/10 dark:text-brand-100">
            {l}
          </span>
        ))}
      </div>
      <button
        onClick={go}
        disabled={busy}
        className="brand-grad glow mt-10 flex cursor-pointer items-center gap-3 rounded-full px-6 py-3 font-medium transition disabled:cursor-wait disabled:opacity-60"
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
