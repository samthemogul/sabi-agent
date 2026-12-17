import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'

export type PushState = 'loading' | 'unsupported' | 'needs-install' | 'unavailable' | 'denied' | 'off' | 'on'

const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
const standalone = () => window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true

function keyBytes(b64url: string): Uint8Array<ArrayBuffer> {
  const b64 = (b64url + '='.repeat((4 - (b64url.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(b64)
  const out = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i)
  return out
}

/** Reminder notifications on this device (Web Push via the service worker). */
export function usePush() {
  const [state, setState] = useState<PushState>('loading')
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
      // iOS only exposes push to apps added to the home screen.
      return setState(isIOS() && !standalone() ? 'needs-install' : 'unsupported')
    }
    try {
      const cfg = await api.pushConfig()
      if (!cfg.available) return setState('unavailable')
      if (Notification.permission === 'denied') return setState('denied')
      const reg = await navigator.serviceWorker.getRegistration()
      const sub = await reg?.pushManager.getSubscription()
      setState(sub ? 'on' : 'off')
    } catch (e) {
      setError((e as Error).message)
      setState('unavailable')
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const enable = useCallback(async () => {
    setError(null)
    try {
      const cfg = await api.pushConfig()
      if (!cfg.public_key) throw new Error('Push isn’t set up on the server yet.')
      if ((await Notification.requestPermission()) !== 'granted') return setState('denied')
      const reg = await navigator.serviceWorker.ready
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(cfg.public_key) })
      await api.pushSubscribe(sub.toJSON())
      setState('on')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  const disable = useCallback(async () => {
    const reg = await navigator.serviceWorker.getRegistration()
    const sub = await reg?.pushManager.getSubscription()
    if (sub) {
      await api.pushUnsubscribe(sub.toJSON()).catch(() => {})
      await sub.unsubscribe()
    }
    setState('off')
  }, [])

  return { state, error, enable, disable, test: api.pushTest }
}
