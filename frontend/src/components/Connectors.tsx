import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { api, type ConnectorsStatus } from '../api'
import { usePush } from '../lib/usePush'
import { GoogleG } from './ToolCard'

/** Everything Sabi can be connected to: what it unlocks, its state, and how to connect/disconnect. */
export function Connectors() {
  const [st, setSt] = useState<ConnectorsStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setSt(await api.connectors())
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])
  useEffect(() => {
    void load()
  }, [load])

  const g = st?.google
  const push = usePush()
  const [tested, setTested] = useState<string | null>(null)
  const connect = async (calendar: boolean, drive = false) => {
    setBusy(drive ? 'drive' : calendar ? 'calendar' : 'google')
    try {
      await api.connectGoogle({ calendar, drive, returnTo: '/connectors' })
    } catch (e) {
      setError((e as Error).message)
      setBusy(null)
    }
  }
  const disconnect = async () => {
    setBusy('disconnect')
    await api.disconnectGoogle().catch((e) => setError((e as Error).message))
    await load()
    setBusy(null)
  }

  return (
    <div className="mx-auto w-full max-w-4xl px-4 py-6 sm:py-8">
      <h1 className="font-display text-2xl font-semibold sm:text-3xl">Connectors</h1>
      <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">Link Sabi to the apps you use, so e fit do more for you.</p>
      {error && <p className="mt-4 text-sm text-red-600">Couldn’t load connectors: {error}</p>}

      <div className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Card
          icon={<GoogleG className="size-5" />}
          title="Google Workspace"
          blurb="Sabi creates Docs, Sheets and Slides in your Drive, with content it writes for you."
          detail={!g?.available ? 'Waiting for Google to be set up on the server.' : g.connected ? `Connected as ${g.email ?? 'your Google account'}` : 'Sabi can only see the files it creates.'}
          state={!st ? 'loading' : !g?.available ? 'unavailable' : g.connected ? 'connected' : 'off'}
          action={
            g?.connected ? (
              <Btn subtle onClick={disconnect} busy={busy === 'disconnect'}>
                Disconnect
              </Btn>
            ) : (
              g?.available && (
                <Btn onClick={() => connect(false)} busy={busy === 'google'}>
                  Connect
                </Btn>
              )
            )
          }
        />
        <Card
          icon={<span className="text-lg">🗂️</span>}
          title="Your Google Drive"
          blurb="Let Sabi find, read and edit your own Docs and Sheets (your CV, budgets, sales sheets). It always asks before changing anything."
          detail={!g?.available ? 'Waiting for Google to be set up on the server.' : g.drive ? 'Sabi can open your Drive files.' : g.connected ? 'Needs one more permission.' : 'Connect Google first.'}
          state={!st ? 'loading' : !g?.available ? 'unavailable' : g.drive ? 'connected' : 'off'}
          action={
            g?.drive || !g?.available ? null : (
              <Btn onClick={() => connect(false, true)} busy={busy === 'drive'}>
                {g.connected ? 'Allow' : 'Connect'}
              </Btn>
            )
          }
        />
        <Card
          icon={<span className="text-lg">📅</span>}
          title="Google Calendar"
          blurb="Put reminders and meetings on your calendar when you ask."
          detail={!g?.available ? 'Waiting for Google to be set up on the server.' : g.calendar ? 'Sabi can add events to your calendar.' : g.connected ? 'Needs one more permission.' : 'Connect Google first.'}
          state={!st ? 'loading' : !g?.available ? 'unavailable' : g.calendar ? 'connected' : 'off'}
          action={
            g?.calendar || !g?.available ? null : (
              <Btn onClick={() => connect(true)} busy={busy === 'calendar'}>
                {g.connected ? 'Allow' : 'Connect'}
              </Btn>
            )
          }
        />
        <Card
          icon={<span className="text-lg">🔔</span>}
          title="Reminder notifications"
          blurb="Sabi taps you on this phone when a reminder is due, even when the app is closed."
          detail={
            push.error ??
            tested ??
            {
              loading: 'Checking…',
              unsupported: 'This browser can’t show notifications.',
              'needs-install': 'On iPhone, install Sabi first (Share → Add to Home Screen), then turn this on.',
              unavailable: 'Not set up on this server yet.',
              denied: 'Notifications are blocked. Allow them in your browser or phone settings.',
              off: 'Off on this device.',
              on: 'On for this device.',
            }[push.state]
          }
          state={push.state === 'loading' ? 'loading' : push.state === 'on' ? 'connected' : push.state === 'off' ? 'off' : 'unavailable'}
          action={
            push.state === 'on' ? (
              <>
                <Btn
                  subtle
                  onClick={async () => {
                    const r = await push.test().catch(() => null)
                    setTested(r ? (r.sent ? 'Test sent. Check your notifications.' : 'No device got it. Turn it off and on again.') : 'Couldn’t send a test.')
                  }}
                >
                  Test
                </Btn>
                <Btn subtle onClick={() => void push.disable()}>
                  Turn off
                </Btn>
              </>
            ) : push.state === 'off' ? (
              <Btn onClick={() => void push.enable()}>Turn on</Btn>
            ) : null
          }
        />
        <Card
          icon={<span className="text-lg">✉️</span>}
          title="Email"
          blurb="Sabi writes and sends emails for you, after you confirm."
          detail={st?.email.available ? 'Ready. Sabi sends from the Sabi address.' : 'Not set up on this server yet.'}
          state={!st ? 'loading' : st.email.available ? 'builtin' : 'unavailable'}
        />
        <Card
          icon={<span className="text-lg">💬</span>}
          title="Text messages (SMS)"
          blurb="Send a quick text to any Nigerian number, after you confirm."
          detail={st?.sms.available ? `Ready · up to ${st.sms.daily_limit} texts a day` : 'Not set up on this server yet.'}
          state={!st ? 'loading' : st.sms.available ? 'builtin' : 'unavailable'}
        />
        <Card
          icon={<span className="text-lg">🔎</span>}
          title="Web research & shopping"
          blurb="Sabi plans, searches the web on its own, reads what it finds and keeps going until the job is done. Finds products with prices and store links."
          detail={st?.research.available ? `Ready · up to ${st.research.daily_limit} research jobs a day` : 'Not set up on this server yet.'}
          state={!st ? 'loading' : st.research.available ? 'builtin' : 'unavailable'}
        />
        <Card icon={<WhatsAppLogo className="size-6" />} title="WhatsApp" blurb="Talk to Sabi from WhatsApp voice notes." state="soon" />
      </div>
    </div>
  )
}

type State = 'loading' | 'connected' | 'builtin' | 'off' | 'unavailable' | 'soon'

const BADGE: Record<State, { label: string; cls: string } | null> = {
  loading: null,
  connected: { label: 'Connected', cls: 'bg-brand-50 text-brand-700 dark:bg-brand-700/20 dark:text-brand-100' },
  builtin: { label: 'On', cls: 'bg-brand-50 text-brand-700 dark:bg-brand-700/20 dark:text-brand-100' },
  off: { label: 'Not connected', cls: 'bg-stone-100 text-stone-600 dark:bg-stone-800 dark:text-stone-300' },
  unavailable: { label: 'Unavailable', cls: 'bg-stone-100 text-stone-500 dark:bg-stone-800 dark:text-stone-400' },
  soon: { label: 'Coming soon', cls: 'bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300' },
}

function Card({ icon, title, blurb, detail, state, action }: {
  icon: ReactNode
  title: string
  blurb: string
  detail?: string
  state: State
  action?: ReactNode
}) {
  const badge = BADGE[state]
  return (
    <div className={`flex min-w-0 flex-col gap-3 rounded-2xl border border-stone-200 bg-white/80 p-4 dark:border-white/10 dark:bg-ink-900/70 ${state === 'soon' ? 'opacity-75' : ''}`}>
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-stone-100 dark:bg-stone-800">{icon}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-medium">{title}</p>
            {badge && <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}>{badge.label}</span>}
          </div>
          <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">{blurb}</p>
        </div>
      </div>
      {(detail || action) && (
        <div className="flex items-center gap-3 border-t border-stone-100 pt-3 text-xs text-stone-500 dark:border-white/10 dark:text-stone-400">
          <span className="min-w-0 flex-1 truncate">{state === 'loading' ? 'Checking…' : detail}</span>
          {action}
        </div>
      )}
    </div>
  )
}

function Btn({ children, onClick, busy, disabled, subtle }: { children: ReactNode; onClick: () => void; busy?: boolean; disabled?: boolean; subtle?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={busy || disabled}
      className={`shrink-0 rounded-full px-4 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
        subtle
          ? 'text-stone-500 hover:bg-stone-100 hover:text-red-600 dark:hover:bg-stone-800'
          : 'bg-stone-900 text-white hover:bg-stone-700 dark:bg-white dark:text-stone-900 dark:hover:bg-stone-200'
      }`}
    >
      {busy ? '…' : children}
    </button>
  )
}

/** WhatsApp brand glyph (Simple Icons path), in WhatsApp green. */
function WhatsAppLogo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} role="img" aria-label="WhatsApp">
      <path
        fill="#25D366"
        d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 0 1-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 0 1-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 0 1 2.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0 0 12.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 0 0 5.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 0 0-3.48-8.413z"
      />
    </svg>
  )
}
