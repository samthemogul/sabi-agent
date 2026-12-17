import { useEffect, useState } from 'react'
import { useRegisterSW } from 'virtual:pwa-register/react'

/** "New version ready" (never auto-reloads mid-call) and "You're offline" banners. */
export function PwaBanners() {
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    updateServiceWorker,
  } = useRegisterSW({
    onRegisteredSW(_url, reg) {
      // Check for a new version every hour while the app stays open.
      if (reg) window.setInterval(() => void reg.update().catch(() => {}), 60 * 60 * 1000)
    },
  })
  const online = useOnline()

  return (
    <div className="pointer-events-none fixed inset-x-0 top-[max(env(safe-area-inset-top),0.75rem)] z-[60] flex flex-col items-center gap-2 px-4">
      {!online && (
        <div role="status" className="pointer-events-auto rounded-full bg-stone-900 px-4 py-2 text-xs font-medium text-white shadow-lg dark:bg-stone-100 dark:text-stone-900">
          You’re offline. Your chats and Library still open; Sabi go reply when network come back.
        </div>
      )}
      {needRefresh && (
        <div role="status" className="pointer-events-auto flex items-center gap-3 rounded-full bg-stone-900 py-1.5 pl-4 pr-1.5 text-xs font-medium text-white shadow-lg dark:bg-stone-100 dark:text-stone-900">
          New version of Sabi dey.
          <button onClick={() => void updateServiceWorker(true)} className="rounded-full bg-brand-600 px-3 py-1 text-white hover:bg-brand-700">
            Update
          </button>
          <button onClick={() => setNeedRefresh(false)} aria-label="Later" className="rounded-full px-2 py-1 opacity-70 hover:opacity-100">
            Later
          </button>
        </div>
      )}
    </div>
  )
}

export function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => {
      window.removeEventListener('online', on)
      window.removeEventListener('offline', off)
    }
  }, [])
  return online
}
