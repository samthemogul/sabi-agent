import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Composer } from './components/Composer'
import { Connectors } from './components/Connectors'
import { Library } from './components/Library'
import { EmptyState } from './components/EmptyState'
import { LanguagePicker } from './components/LanguagePicker'
import { LiveView } from './components/LiveView'
import { Messages } from './components/Messages'
import { Sidebar } from './components/Sidebar'
import { SignIn } from './components/SignIn'
import { api } from './api'
import { newChatId, useChats, type Chat } from './lib/chats'
import { useAuth } from './lib/auth'
import { ChatActionsContext, type ChatActions } from './lib/chatActions'
import { useCamera } from './lib/useCamera'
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

/** The chat id lives in the URL (/c/<id>) so refresh, back/forward and bookmarks work. */
function chatIdFromPath(): string | null {
  const m = window.location.pathname.match(/^\/c\/([A-Za-z0-9_-]{1,128})$/)
  return m ? m[1] : null
}
type Page = 'chat' | 'library' | 'connectors'
const pageFromPath = (): Page =>
  window.location.pathname === '/library' ? 'library' : window.location.pathname === '/connectors' ? 'connectors' : 'chat'

function ChatApp({ userId }: { userId: string }) {
  const { chats: allChats, loaded: chatsLoaded } = useChats(userId)
  const [activeId, setActiveId] = useState(() => chatIdFromPath() ?? newChatId())
  const [sidebar, setSidebar] = useState(false)
  const [view, setView] = useState<Page>(pageFromPath)
  const [pendingDelete, setPendingDelete] = useState<{ chat: Chat; timer: number } | null>(null)

  // A chat being deleted disappears immediately; the server delete runs after the undo window.
  const chats = useMemo(() => allChats.filter((c) => c.id !== pendingDelete?.chat.id), [allChats, pendingDelete])
  const activeChat = chats.find((c) => c.id === activeId)

  const navigate = useCallback((id: string, isNew = false) => {
    setActiveId(id)
    setView('chat')
    const path = isNew ? '/' : `/c/${id}`
    if (window.location.pathname !== path) window.history.pushState({ id }, '', path)
  }, [])

  useEffect(() => {
    const onPop = () => {
      const p = pageFromPath()
      setView(p)
      if (p === 'chat') setActiveId(chatIdFromPath() ?? newChatId())
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  // Once a brand-new chat gets its first message (and so exists), give it its own URL.
  useEffect(() => {
    if (view === 'chat' && activeChat && window.location.pathname === '/') window.history.replaceState({ id: activeId }, '', `/c/${activeId}`)
  }, [activeChat, activeId, view])

  const openPage = useCallback((p: 'library' | 'connectors') => {
    setView(p)
    if (window.location.pathname !== `/${p}`) window.history.pushState({ page: p }, '', `/${p}`)
  }, [])

  const newChat = useCallback(() => navigate(newChatId(), true), [navigate])

  const deleteChat = useCallback(
    (chat: Chat) => {
      if (pendingDelete) {
        // Commit the previous pending delete now rather than dropping it.
        window.clearTimeout(pendingDelete.timer)
        void api.deleteChat(pendingDelete.chat.id).catch(() => {})
      }
      const timer = window.setTimeout(() => {
        void api.deleteChat(chat.id).catch(() => {})
        setPendingDelete(null)
      }, 5000)
      setPendingDelete({ chat, timer })
      if (chat.id === activeId) newChat()
    },
    [pendingDelete, activeId, newChat],
  )

  const undoDelete = () => {
    if (!pendingDelete) return
    window.clearTimeout(pendingDelete.timer)
    setPendingDelete(null)
  }

  // Don't lose a pending delete if the tab closes during the undo window.
  useEffect(() => {
    if (!pendingDelete) return
    const flush = () => {
      void api.deleteChat(pendingDelete.chat.id).catch(() => {})
    }
    window.addEventListener('pagehide', flush)
    return () => window.removeEventListener('pagehide', flush)
  }, [pendingDelete])

  // Back from Google's consent screen (?google=connected|cancelled|error|expired): say so, then clean the URL.
  const [flash, setFlash] = useState<string | null>(() => {
    const g = new URLSearchParams(window.location.search).get('google')
    const msg: Record<string, string> = {
      connected: 'Google connected. Sabi can now create Docs, Sheets and Slides for you.',
      cancelled: 'Google connection cancelled.',
      error: 'Couldn’t connect Google. Please try again.',
      expired: 'That Google link expired. Please try connecting again.',
    }
    return g ? (msg[g] ?? null) : null
  })
  useEffect(() => {
    if (!flash) return
    const url = new URL(window.location.href)
    url.searchParams.delete('google')
    window.history.replaceState(window.history.state, '', url.pathname + url.search)
    const t = window.setTimeout(() => setFlash(null), 5000)
    return () => window.clearTimeout(t)
  }, [flash])

  const camera = useCamera()
  const chat = useSabiChat(userId, activeId, activeChat, camera)
  const { send: chatSend, researchUpdate } = chat
  const chatActions = useMemo<ChatActions>(() => ({ uid: userId, send: chatSend, researchUpdate }), [userId, chatSend, researchUpdate])
  const empty = chat.loaded && chat.items.length === 0
  const lang = languageByCode(chat.language)

  return (
    <div className="flex h-dvh">
      {chat.videoOn && <LiveView chat={chat} camera={camera} />}
      <Sidebar
        uid={userId}
        chats={chats}
        activeId={activeId}
        open={sidebar}
        onClose={() => setSidebar(false)}
        onSelect={(id) => navigate(id)}
        onNew={newChat}
        onDelete={deleteChat}
        page={view}
        onPage={openPage}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-stone-200/70 bg-stone-50/80 backdrop-blur dark:border-stone-800/70 dark:bg-stone-950/80">
          <div className="mx-auto flex max-w-3xl items-center gap-2 px-4 py-3">
            <IconButton label="Open chats" onClick={() => setSidebar(true)} className="lg:hidden">
              <path d="M4 6h16M4 12h16M4 18h16" />
            </IconButton>
            <div className="min-w-0 leading-tight">
              <p className={`truncate font-semibold tracking-tight ${view !== 'chat' ? 'lg:hidden' : ''}`}>
                {view === 'library' ? 'Library' : view === 'connectors' ? 'Connectors' : (activeChat?.title ?? 'New chat')}
              </p>
              {view === 'chat' && activeChat?.folder && <p className="truncate text-[11px] text-stone-500">📁 {activeChat.folder}</p>}
            </div>
            <div className="ml-auto flex shrink-0 items-center gap-1 sm:gap-1.5">
              {view === 'chat' && <LanguagePicker value={chat.language} onChange={chat.setLanguage} />}
              <AccountMenu />
            </div>
          </div>
        </header>

        {view === 'library' ? (
          <main data-scroll className="flex-1 overflow-y-auto">
            <Library uid={userId} onOpenChat={(id) => navigate(id)} />
          </main>
        ) : view === 'connectors' ? (
          <main data-scroll className="flex-1 overflow-y-auto">
            <Connectors />
          </main>
        ) : (
        <>
        <main data-scroll className="flex-1 overflow-y-auto">
          <div className="mx-auto flex min-h-full max-w-3xl flex-col px-4">
            {!chat.loaded || !chatsLoaded ? null : empty ? <EmptyState onPick={chat.send} /> : (
              <ChatActionsContext.Provider value={chatActions}>
                <Messages items={chat.items} waiting={chat.waiting} />
              </ChatActionsContext.Provider>
            )}
          </div>
        </main>

        <footer className="bg-gradient-to-t from-stone-50 via-stone-50 to-transparent pb-[max(env(safe-area-inset-bottom),1rem)] pt-2 dark:from-stone-950 dark:via-stone-950">
          <div className="mx-auto max-w-3xl px-4">
            <Composer chat={chat} camera={camera} />
            <p className="mt-2 text-center text-[11px] text-stone-400">
              {!AGENT_ID
                ? 'Agent not configured — set VITE_ELEVENLABS_AGENT_ID.'
                : !lang.voice
                  ? `${lang.label}: Sabi reads and writes it; spoken replies are still experimental.`
                  : 'Sabi confirms before sending mail. Voice by ElevenLabs.'}
            </p>
          </div>
        </footer>
        </>
        )}
      </div>

      {flash && (
        <div role="status" className="fixed left-1/2 top-4 z-50 -translate-x-1/2 rounded-full bg-stone-900 px-5 py-2.5 text-sm text-white shadow-xl dark:bg-stone-100 dark:text-stone-900">
          {flash}
        </div>
      )}

      {pendingDelete && (
        <div role="status" className="fixed bottom-24 left-1/2 z-50 flex -translate-x-1/2 items-center gap-4 rounded-full bg-stone-900 py-2.5 pl-5 pr-2 text-sm text-white shadow-xl dark:bg-stone-100 dark:text-stone-900">
          <span className="max-w-[50vw] truncate">Deleted “{pendingDelete.chat.title}”</span>
          <button onClick={undoDelete} className="rounded-full px-3 py-1 font-semibold text-brand-500 hover:bg-white/10 dark:text-brand-700 dark:hover:bg-stone-900/10">
            Undo
          </button>
        </div>
      )}

    </div>
  )
}

function IconButton({ label, onClick, children, className = '' }: { label: string; onClick: () => void; children: React.ReactNode; className?: string }) {
  return (
    <button onClick={onClick} aria-label={label} title={label} className={`grid size-9 shrink-0 place-items-center rounded-full text-stone-600 transition hover:bg-stone-200 dark:text-stone-300 dark:hover:bg-stone-800 ${className}`}>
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
