import { useEffect, useState } from 'react'

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

const DISMISS_KEY = 'sabi.install.dismissed'
const standalone = () => window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true
const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

// Chrome fires this once, early: catch it at module load so the card can use it later.
let deferred: BeforeInstallPromptEvent | null = null
const listeners = new Set<() => void>()
window.addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault()
  deferred = e as BeforeInstallPromptEvent
  listeners.forEach((l) => l())
})
window.addEventListener('appinstalled', () => {
  deferred = null
  listeners.forEach((l) => l())
})

/** "Install Sabi" in the sidebar: Android/desktop Chrome one-tap install, iOS Share-sheet hint. */
export function InstallCard() {
  const [, force] = useState(0)
  const [dismissed, setDismissed] = useState(() => {
    try {
      return localStorage.getItem(DISMISS_KEY) === '1'
    } catch {
      return false
    }
  })
  const [iosHelp, setIosHelp] = useState(false)

  useEffect(() => {
    const l = () => force((n) => n + 1)
    listeners.add(l)
    return () => void listeners.delete(l)
  }, [])

  if (dismissed || standalone() || (!deferred && !isIOS())) return null

  const dismiss = () => {
    setDismissed(true)
    try {
      localStorage.setItem(DISMISS_KEY, '1')
    } catch {
      /* ignore */
    }
  }

  return (
    <div className="m-2 rounded-2xl border border-stone-200 bg-white/80 p-3 text-sm dark:border-white/10 dark:bg-ink-900/70">
      <div className="flex items-start gap-3">
        <img src="/pwa-192.png" alt="" className="size-9 rounded-xl" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">Install Sabi</p>
          <p className="text-xs text-stone-500 dark:text-stone-400">Open am from your home screen like any app.</p>
        </div>
        <button onClick={dismiss} aria-label="Dismiss" className="-m-1 rounded-full p-1 text-stone-400 hover:text-stone-700 dark:hover:text-stone-200">
          <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>
      {iosHelp ? (
        <p className="mt-2 rounded-xl bg-stone-50 p-2.5 text-xs leading-relaxed text-stone-600 dark:bg-stone-800 dark:text-stone-300">
          In Safari, tap <b>Share</b> <span aria-hidden>⎋</span> then <b>Add to Home Screen</b>.
        </p>
      ) : (
        <button
          onClick={async () => {
            if (deferred) {
              await deferred.prompt()
              const { outcome } = await deferred.userChoice
              deferred = null
              if (outcome === 'accepted') dismiss()
              force((n) => n + 1)
            } else setIosHelp(true)
          }}
          className="mt-2 w-full rounded-full bg-brand-600 py-1.5 text-xs font-medium text-white hover:bg-brand-700"
        >
          Install
        </button>
      )}
    </div>
  )
}
