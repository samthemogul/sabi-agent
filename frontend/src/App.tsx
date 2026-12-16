import { useEffect, useRef, useState } from 'react'
import { ActivityDrawer } from './components/ActivityDrawer'
import { Composer } from './components/Composer'
import { EmptyState } from './components/EmptyState'
import { LanguagePicker } from './components/LanguagePicker'
import { Messages } from './components/Messages'
import { SignIn } from './components/SignIn'
import { useAuth } from './lib/auth'
import { languageByCode } from './lib/languages'
import { AGENT_ID, useSabiChat } from './lib/useSabiChat'

export default function App() {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="grid min-h-dvh place-items-center">
        <img src="/favicon.svg" alt="Sabi" className="size-14 animate-pulse rounded-2xl" />
      </div>
    )
  }
  if (!user) return <SignIn />
  // key: a different account gets a completely fresh chat state.
  return <ChatApp key={user.uid} userId={user.uid} />
}

function ChatApp({ userId }: { userId: string }) {
  const chat = useSabiChat(userId)
  const [drawer, setDrawer] = useState(false)
  const empty = chat.items.length === 0
  const lang = languageByCode(chat.language)

  return (
    <div className="flex h-dvh flex-col">
      <header className="sticky top-0 z-20 border-b border-stone-200/70 bg-stone-50/80 backdrop-blur dark:border-stone-800/70 dark:bg-stone-950/80">
        <div className="mx-auto flex max-w-3xl items-center gap-2 px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <img src="/favicon.svg" alt="" className="size-8 rounded-lg" />
            <div className="min-w-0 leading-tight">
              <p className="font-semibold tracking-tight">Sabi</p>
              <p className="hidden truncate text-[11px] text-stone-500 sm:block">Talk am, Sabi go do am</p>
            </div>
          </div>
          <div className="ml-auto flex items-center gap-1.5">
            <LanguagePicker value={chat.language} onChange={chat.setLanguage} />
            <IconButton label="What Sabi has done" onClick={() => setDrawer(true)}>
              <path d="M4 6h16M4 12h16M4 18h10" />
            </IconButton>
            {!empty && (
              <IconButton label="New chat" onClick={chat.reset}>
                <path d="M12 5v14M5 12h14" />
              </IconButton>
            )}
            <AccountMenu />
          </div>
        </div>
      </header>

      <main className="flex-1 overflow-y-auto">
        <div className="mx-auto flex min-h-full max-w-3xl flex-col px-4">
          {empty ? <EmptyState onPick={chat.send} /> : <Messages items={chat.items} waiting={chat.waiting} />}
        </div>
      </main>

      <footer className="bg-gradient-to-t from-stone-50 via-stone-50 to-transparent pb-[max(env(safe-area-inset-bottom),1rem)] pt-2 dark:from-stone-950 dark:via-stone-950">
        <div className="mx-auto max-w-3xl px-4">
          <Composer chat={chat} />
          <p className="mt-2 text-center text-[11px] text-stone-400">
            {!AGENT_ID
              ? 'Agent not configured — set VITE_ELEVENLABS_AGENT_ID.'
              : !lang.voice
                ? `${lang.label}: Sabi reads and writes it; spoken replies are still experimental.`
                : 'Sabi confirms before placing orders or sending mail. Voice by ElevenLabs.'}
          </p>
        </div>
      </footer>

      <ActivityDrawer open={drawer} onClose={() => setDrawer(false)} />
    </div>
  )
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} aria-label={label} title={label} className="grid size-9 place-items-center rounded-full text-stone-600 transition hover:bg-stone-200 dark:text-stone-300 dark:hover:bg-stone-800">
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        {children}
      </svg>
    </button>
  )
}

function AccountMenu() {
  const { user, signOut } = useAuth()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  if (!user) return null
  const initial = (user.displayName || user.email || '?').trim()[0]?.toUpperCase()
  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-label="Account" className="ml-1 grid size-8 place-items-center overflow-hidden rounded-full bg-brand-600 text-sm font-semibold text-white">
        {user.photoURL ? <img src={user.photoURL} alt="" className="size-full object-cover" referrerPolicy="no-referrer" /> : initial}
      </button>
      {open && (
        <div className="absolute right-0 top-10 z-30 w-60 rounded-2xl border border-stone-200 bg-white p-2 shadow-xl dark:border-stone-800 dark:bg-stone-900">
          <div className="px-3 py-2">
            <p className="truncate text-sm font-medium">{user.displayName || 'Signed in'}</p>
            <p className="truncate text-xs text-stone-500">{user.email}</p>
          </div>
          <button onClick={signOut} className="w-full rounded-xl px-3 py-2 text-left text-sm text-red-600 hover:bg-stone-100 dark:hover:bg-stone-800">
            Sign out
          </button>
        </div>
      )}
    </div>
  )
}
