import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { groupChats, renameChat, searchChats, setArchived, setFolder, setPinned, type Chat } from '../lib/chats'
import { InstallCard } from './InstallCard'

interface Props {
  uid: string
  chats: Chat[]
  activeId: string
  open: boolean // mobile drawer state (always visible on lg+)
  onClose: () => void
  onSelect: (id: string) => void
  onNew: () => void
  onDelete: (chat: Chat) => void
  page: 'chat' | 'library' | 'connectors'
  onPage: (p: 'library' | 'connectors') => void
}

export function Sidebar({ uid, chats, activeId, open, onClose, onSelect, onNew, onDelete, page, onPage }: Props) {
  const libraryActive = page !== 'chat'
  const [q, setQ] = useState('')
  const [showArchived, setShowArchived] = useState(false)
  const folders = useMemo(() => [...new Set(chats.map((c) => c.folder).filter(Boolean) as string[])].sort(), [chats])
  const results = useMemo(() => (q.trim() ? searchChats(chats, q) : null), [chats, q])
  const groups = useMemo(() => groupChats(chats), [chats])

  const select = (id: string) => {
    onSelect(id)
    onClose()
  }

  return (
    <>
      <div onClick={onClose} className={`fixed inset-0 z-30 bg-stone-950/40 transition-opacity lg:hidden ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`} />
      <aside
        aria-label="Chats"
        className={`fixed inset-y-0 left-0 z-40 flex w-[85vw] max-w-xs flex-col border-r border-stone-200 bg-stone-100 transition-transform duration-300 lg:static lg:z-auto lg:w-72 lg:max-w-none lg:translate-x-0 dark:border-stone-800 dark:bg-stone-900 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center gap-2 px-3 pb-2 pt-3">
          <img src="/favicon.svg" alt="" className="size-7 rounded-lg" />
          <span className="font-semibold tracking-tight">Sabi</span>
          <button
            onClick={() => {
              onNew()
              onClose()
            }}
            className="ml-auto flex items-center gap-1.5 rounded-full bg-stone-900 px-3 py-1.5 text-sm font-medium text-white transition hover:bg-stone-700 dark:bg-white dark:text-stone-900 dark:hover:bg-stone-200"
          >
            <Icon d="M12 5v14M5 12h14" className="size-4" /> New chat
          </button>
        </div>

        <div className="px-3 pb-2">
          <label className="flex items-center gap-2 rounded-xl bg-white px-3 py-2 ring-1 ring-stone-200 focus-within:ring-brand-500 dark:bg-stone-950 dark:ring-stone-800">
            <Icon d="M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14zM20 20l-3.5-3.5" className="size-4 text-stone-400" />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => e.key === 'Escape' && setQ('')}
              placeholder="Search chats"
              aria-label="Search chats"
              className="w-full bg-transparent text-sm outline-none placeholder:text-stone-400"
            />
          </label>
        </div>

        <div className="space-y-0.5 px-2 pb-1">
          {(
            [
              ['library', 'Library', 'M4 19.5V5a2 2 0 0 1 2-2h3v18H6a2 2 0 0 1-2-1.5zM9 3h4v18H9zM14.5 3.6l3.9-1 4 15.5-3.9 1z'],
              ['connectors', 'Connectors', 'M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0V7zM12 16v5'],
            ] as const
          ).map(([key, label, d]) => (
            <button
              key={key}
              onClick={() => {
                onPage(key)
                onClose()
              }}
              aria-current={page === key ? 'page' : undefined}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                page === key ? 'bg-white shadow-sm dark:bg-stone-800' : 'hover:bg-stone-200/70 dark:hover:bg-stone-800/60'
              }`}
            >
              <Icon d={d} className="size-4" />
              {label}
            </button>
          ))}
        </div>

        <nav className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
          {results ? (
            <Section label={`${results.length} result${results.length === 1 ? '' : 's'}`}>
              {results.length === 0 && <p className="px-3 py-2 text-sm text-stone-400">No chat matches “{q}”.</p>}
              {results.map((c) => (
                <Row key={c.id} uid={uid} chat={c} active={!libraryActive && c.id === activeId} folders={folders} onSelect={select} onDelete={onDelete} snippet={snippetFor(c, q)} />
              ))}
            </Section>
          ) : chats.length === 0 ? (
            <p className="px-3 py-6 text-center text-sm text-stone-400">Your chats will show up here.</p>
          ) : (
            groups.map((g) =>
              g.key === 'archived' ? (
                <div key={g.key} className="mt-3">
                  <button onClick={() => setShowArchived((s) => !s)} className="flex w-full items-center gap-1 px-3 py-1.5 text-xs font-medium text-stone-500 hover:text-stone-800 dark:hover:text-stone-200">
                    <Icon d={showArchived ? 'M6 9l6 6 6-6' : 'M9 6l6 6-6 6'} className="size-3.5" /> Archived ({g.chats.length})
                  </button>
                  {showArchived && g.chats.map((c) => <Row key={c.id} uid={uid} chat={c} active={!libraryActive && c.id === activeId} folders={folders} onSelect={select} onDelete={onDelete} />)}
                </div>
              ) : (
                <Section key={g.key} label={g.label} icon={g.key.startsWith('folder:') ? '📁' : g.key === 'pinned' ? '📌' : undefined}>
                  {g.chats.map((c) => (
                    <Row key={c.id} uid={uid} chat={c} active={!libraryActive && c.id === activeId} folders={folders} onSelect={select} onDelete={onDelete} />
                  ))}
                </Section>
              ),
            )
          )}
        </nav>
        <InstallCard />
      </aside>
    </>
  )
}

function snippetFor(c: Chat, q: string): string | undefined {
  const term = q.trim().toLowerCase().split(/\s+/)[0]
  if (!term || c.title.toLowerCase().includes(term)) return undefined
  const i = c.searchText.indexOf(term)
  if (i === -1) return undefined
  return (i > 20 ? '…' : '') + c.searchText.slice(Math.max(0, i - 20), i + 50).trim() + '…'
}

function Section({ label, icon, children }: { label: string; icon?: string; children: ReactNode }) {
  return (
    <div className="mt-3 first:mt-1">
      <p className="truncate px-3 pb-1 text-xs font-medium text-stone-500">
        {icon && <span className="mr-1">{icon}</span>}
        {label}
      </p>
      <ul>{children}</ul>
    </div>
  )
}

function Row({ uid, chat, active, folders, onSelect, onDelete, snippet }: {
  uid: string
  chat: Chat
  active: boolean
  folders: string[]
  onSelect: (id: string) => void
  onDelete: (c: Chat) => void
  snippet?: string
}) {
  const [menu, setMenu] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [title, setTitle] = useState(chat.title)

  const save = async () => {
    setRenaming(false)
    if (title.trim() && title.trim() !== chat.title) await renameChat(uid, chat.id, title)
    else setTitle(chat.title)
  }

  return (
    <li className="group relative">
      {renaming ? (
        <input
          autoFocus
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void save()
            if (e.key === 'Escape') {
              setTitle(chat.title)
              setRenaming(false)
            }
          }}
          maxLength={120}
          aria-label="Chat title"
          className="w-full rounded-lg bg-white px-3 py-2 text-sm outline-none ring-2 ring-brand-500 dark:bg-stone-950"
        />
      ) : (
        <button
          onClick={() => onSelect(chat.id)}
          aria-current={active ? 'page' : undefined}
          className={`block w-full rounded-lg py-2 pl-3 pr-9 text-left text-sm transition ${
            active ? 'bg-white font-medium shadow-sm dark:bg-stone-800' : 'hover:bg-stone-200/70 dark:hover:bg-stone-800/60'
          }`}
        >
          <span className="block truncate">{chat.title}</span>
          {snippet && <span className="mt-0.5 block truncate text-xs text-stone-500">{snippet}</span>}
        </button>
      )}
      {!renaming && (
        <button
          onClick={() => setMenu((m) => !m)}
          aria-label={`Options for ${chat.title}`}
          aria-expanded={menu}
          className={`absolute right-1 top-1.5 grid size-7 place-items-center rounded-md text-stone-500 hover:bg-stone-300/60 dark:hover:bg-stone-700 ${
            menu || active ? 'opacity-100' : 'opacity-100 lg:opacity-0 lg:group-hover:opacity-100'
          }`}
        >
          <svg viewBox="0 0 24 24" className="size-4" fill="currentColor">
            <circle cx="5" cy="12" r="1.8" />
            <circle cx="12" cy="12" r="1.8" />
            <circle cx="19" cy="12" r="1.8" />
          </svg>
        </button>
      )}
      {menu && (
        <ChatMenu
          chat={chat}
          folders={folders}
          onClose={() => setMenu(false)}
          onRename={() => {
            setTitle(chat.title)
            setRenaming(true)
          }}
          onPin={() => setPinned(uid, chat.id, !chat.pinned)}
          onArchive={() => setArchived(uid, chat.id, !chat.archived)}
          onFolder={(f) => setFolder(uid, chat.id, f)}
          onDelete={() => onDelete(chat)}
        />
      )}
    </li>
  )
}

function ChatMenu({ chat, folders, onClose, onRename, onPin, onArchive, onFolder, onDelete }: {
  chat: Chat
  folders: string[]
  onClose: () => void
  onRename: () => void
  onPin: () => void
  onArchive: () => void
  onFolder: (f: string | null) => void
  onDelete: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [folderMode, setFolderMode] = useState(false)
  const [newFolder, setNewFolder] = useState('')

  useEffect(() => {
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && onClose()
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', esc)
    }
  }, [onClose])

  const act = (fn: () => void) => () => {
    fn()
    onClose()
  }

  return (
    <div ref={ref} role="menu" className="absolute right-1 top-9 z-50 w-56 rounded-xl border border-stone-200 bg-white p-1 text-sm shadow-xl dark:border-stone-700 dark:bg-stone-900">
      {!folderMode ? (
        <>
          <MenuItem onClick={act(onRename)} icon="M4 20h4L19 9l-4-4L4 16v4z">Rename</MenuItem>
          {!chat.archived && <MenuItem onClick={act(onPin)} icon="M12 17v5M8 3h8l-1 7 3 3H6l3-3-1-7z">{chat.pinned ? 'Unpin' : 'Pin'}</MenuItem>}
          <MenuItem onClick={() => setFolderMode(true)} icon="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z">
            Move to folder…
          </MenuItem>
          <MenuItem onClick={act(onArchive)} icon="M4 7h16v3H4zM5 10v9h14v-9M10 14h4">{chat.archived ? 'Unarchive' : 'Archive'}</MenuItem>
          <div className="my-1 h-px bg-stone-200 dark:bg-stone-700" />
          <MenuItem onClick={act(onDelete)} icon="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" danger>
            Delete
          </MenuItem>
        </>
      ) : (
        <div className="p-1">
          <p className="px-2 pb-1 text-xs font-medium text-stone-500">Move “{chat.title}” to</p>
          {folders.map((f) => (
            <MenuItem key={f} onClick={act(() => onFolder(f))} icon="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z">
              {f} {chat.folder === f && '✓'}
            </MenuItem>
          ))}
          {chat.folder && (
            <MenuItem onClick={act(() => onFolder(null))} icon="M6 6l12 12M18 6L6 18">
              Remove from folder
            </MenuItem>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (newFolder.trim()) act(() => onFolder(newFolder))()
            }}
            className="mt-1 flex gap-1"
          >
            <input
              autoFocus
              value={newFolder}
              onChange={(e) => setNewFolder(e.target.value)}
              maxLength={40}
              placeholder="New folder name"
              aria-label="New folder name"
              className="min-w-0 flex-1 rounded-lg bg-stone-100 px-2 py-1.5 text-sm outline-none focus:ring-2 focus:ring-brand-500 dark:bg-stone-800"
            />
            <button type="submit" className="rounded-lg bg-brand-600 px-2.5 text-white disabled:opacity-40" disabled={!newFolder.trim()}>
              Add
            </button>
          </form>
        </div>
      )}
    </div>
  )
}

function MenuItem({ onClick, icon, danger, children }: { onClick: () => void; icon: string; danger?: boolean; children: ReactNode }) {
  return (
    <button
      role="menuitem"
      onClick={onClick}
      className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-stone-100 dark:hover:bg-stone-800 ${danger ? 'text-red-600' : ''}`}
    >
      <Icon d={icon} className="size-4 shrink-0 opacity-70" />
      <span className="truncate">{children}</span>
    </button>
  )
}

function Icon({ d, className = 'size-5' }: { d: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  )
}
