/**
 * Chats and messages in Firestore: users/{uid}/chats/{chatId}/messages/{msgId}.
 *
 * The browser reads and writes these directly (firestore.rules enforces owner-only access and
 * message shape; messages are append-only). Deleting a chat goes through the backend so the
 * messages subcollection is removed with it.
 */
import {
  collection,
  doc,
  increment,
  limit,
  limitToLast,
  onSnapshot,
  orderBy,
  query,
  setDoc,
  Timestamp,
  updateDoc,
  writeBatch,
  type DocumentData,
} from 'firebase/firestore'
import { useEffect, useState } from 'react'
import { db } from './db'

export interface Chat {
  id: string
  title: string
  /** 'auto' = from the first message, 'agent' = Sabi named it, 'user' = renamed by hand (never overwritten). */
  titleSource: 'auto' | 'agent' | 'user'
  pinned: boolean
  folder: string | null
  archived: boolean
  createdAt: Date
  updatedAt: Date
  lastMessagePreview: string
  searchText: string
  messageCount: number
}

export type ChatItem =
  | { kind: 'text'; id: string; role: 'user' | 'agent'; text: string; via: 'text' | 'voice'; attachment?: 'camera'; streaming?: boolean; createdAt?: Date }
  | { kind: 'tool'; id: string; callId: string; tool: string; ok: boolean; result?: Record<string, unknown>; error?: string; needs?: string; createdAt?: Date }
  | { kind: 'notice'; id: string; text: string; tone: 'info' | 'error'; createdAt?: Date }
  // Local only (never saved): a tool Sabi has started and not finished yet.
  | { kind: 'pending'; id: string; tool: string; createdAt?: Date }

export type NewChatItem = DistributiveOmit<ChatItem, 'id' | 'createdAt'>
type DistributiveOmit<T, K extends keyof T> = T extends unknown ? Omit<T, K> : never

const chatsCol = (uid: string) => collection(db, 'users', uid, 'chats')
const chatRef = (uid: string, chatId: string) => doc(db, 'users', uid, 'chats', chatId)
const messagesCol = (uid: string, chatId: string) => collection(db, 'users', uid, 'chats', chatId, 'messages')

export const newChatId = () => crypto.randomUUID().replace(/-/g, '')

const toDate = (v: unknown) => (v instanceof Timestamp ? v.toDate() : new Date())

function toChat(id: string, d: DocumentData): Chat {
  return {
    id,
    title: d.title || 'New chat',
    titleSource: d.titleSource ?? 'auto',
    pinned: !!d.pinned,
    folder: d.folder ?? null,
    archived: !!d.archived,
    createdAt: toDate(d.createdAt),
    updatedAt: toDate(d.updatedAt),
    lastMessagePreview: d.lastMessagePreview ?? '',
    searchText: d.searchText ?? '',
    messageCount: d.messageCount ?? 0,
  }
}

function toItem(id: string, d: DocumentData): ChatItem | null {
  const createdAt = toDate(d.createdAt)
  if (d.kind === 'text') return { kind: 'text', id, role: d.role, text: d.text, via: d.via ?? 'text', attachment: d.attachment === 'camera' ? 'camera' : undefined, createdAt }
  if (d.kind === 'tool')
    return { kind: 'tool', id, callId: d.callId, tool: d.tool, ok: !!d.ok, result: d.result ?? undefined, error: d.error ?? undefined, needs: d.needs ?? undefined, createdAt }
  if (d.kind === 'notice') return { kind: 'notice', id, text: d.text, tone: d.tone ?? 'info', createdAt }
  return null
}

/** Live list of the user's chats, most recently active first (bounded). */
export function useChats(uid: string, max = 300) {
  const [chats, setChats] = useState<Chat[]>([])
  const [loaded, setLoaded] = useState(false)
  useEffect(() => {
    const q = query(chatsCol(uid), orderBy('updatedAt', 'desc'), limit(max))
    return onSnapshot(q, (snap) => {
      setChats(snap.docs.map((d) => toChat(d.id, d.data())))
      setLoaded(true)
    })
  }, [uid, max])
  return { chats, loaded }
}

/** Live transcript of one chat (last 300 messages). Local writes appear instantly (latency compensation). */
export function useMessages(uid: string, chatId: string, max = 300) {
  const [items, setItems] = useState<ChatItem[]>([])
  const [loadedFor, setLoadedFor] = useState<string | null>(null)
  useEffect(() => {
    const q = query(messagesCol(uid, chatId), orderBy('createdAt', 'asc'), limitToLast(max))
    return onSnapshot(q, (snap) => {
      setItems(snap.docs.flatMap((d) => toItem(d.id, d.data()) ?? []))
      setLoadedFor(chatId)
    })
  }, [uid, chatId, max])
  // Never show the previous chat's messages while the new one loads.
  return { items: loadedFor === chatId ? items : [], loaded: loadedFor === chatId }
}

const FILLER = /^(abeg|abeg o|please|pls|biko|ẹ jọ̀ọ́|e jowo|jọ̀ọ́|don allah|sannu|hello|hi|hey|how far|good (morning|afternoon|evening))[,!.\s]+/i

/** Short title from the first user message, until the user renames it. */
export function titleFrom(text: string): string {
  let t = text.trim().replace(/\s+/g, ' ')
  for (let i = 0; i < 2; i++) t = t.replace(FILLER, '')
  t = t.replace(/[.?!]+$/, '')
  const words = t.split(' ')
  const short = words.slice(0, 6).join(' ')
  const title = short.length > 48 ? short.slice(0, 47).trimEnd() + '…' : words.length > 6 ? short + '…' : short
  return title ? title[0].toUpperCase() + title.slice(1) : 'New chat'
}

function previewOf(item: NewChatItem): string {
  if (item.kind === 'pending') return ''
  if (item.kind === 'text')
    return item.text
      .replace(/^\s*(#{1,6}|[-*+]|\d+\.|>|\|)\s*/gm, '') // headings, list markers, quotes, table pipes
      .replace(/[*_`|]+/g, '')
      .replace(/\s+/g, ' ')
      .trim()
  if (item.kind === 'tool') return item.ok ? `✓ ${item.tool.replace(/_/g, ' ')}` : `✗ ${item.tool.replace(/_/g, ' ')} failed`
  return item.text
}

/**
 * Append a message and update the chat's metadata in one atomic batch. The chat doc is created
 * on the first message, so "New chat" never leaves empty chats behind.
 */
export async function appendMessage(uid: string, chatId: string, item: NewChatItem, chat: Chat | undefined) {
  const batch = writeBatch(db)
  const now = Timestamp.now()
  const msg: Record<string, unknown> = { ...item, createdAt: now }
  for (const k of Object.keys(msg)) if (msg[k] === undefined) delete msg[k]
  batch.set(doc(messagesCol(uid, chatId)), msg)

  const preview = previewOf(item).slice(0, 280)
  const searchable = item.kind === 'text' ? item.text : ''
  if (!chat) {
    batch.set(chatRef(uid, chatId), {
      title: item.kind === 'text' && item.role === 'user' ? titleFrom(item.text) : 'New chat',
      titleSource: 'auto',
      pinned: false,
      folder: null,
      archived: false,
      createdAt: now,
      updatedAt: now,
      lastMessagePreview: preview,
      // Client-side search index: Firestore has no full-text search, so each chat keeps a capped,
      // lower-cased digest of its text. Good enough for "find that supervisor reminder"; swap for
      // Typesense/Algolia when chat volume demands it.
      searchText: searchable.toLowerCase().slice(0, 7900),
      messageCount: 1,
    })
  } else {
    const patch: Record<string, unknown> = { updatedAt: now, lastMessagePreview: preview, messageCount: increment(1) }
    if (searchable) patch.searchText = (chat.searchText + ' ' + searchable.toLowerCase()).slice(-7900)
    // A chat that started with the agent/tool gets its title from the first thing the user says.
    if (chat.title === 'New chat' && chat.titleSource !== 'user' && item.kind === 'text' && item.role === 'user') patch.title = titleFrom(item.text)
    batch.update(chatRef(uid, chatId), patch)
  }
  await batch.commit()
}

export const renameChat = (uid: string, chatId: string, title: string) =>
  updateDoc(chatRef(uid, chatId), { title: title.trim().slice(0, 120) || 'New chat', titleSource: 'user' })

/** Sabi's own title for the chat. Never overrides a name the user chose. */
export async function setAgentTitle(uid: string, chatId: string, title: string, current: Chat | undefined) {
  const clean = title.replace(/["“”]/g, '').replace(/[.!?]+$/, '').trim().slice(0, 80)
  if (!clean || current?.titleSource === 'user') return
  await setDoc(chatRef(uid, chatId), { title: clean, titleSource: 'agent', updatedAt: Timestamp.now() }, { merge: true })
}
export const setPinned = (uid: string, chatId: string, pinned: boolean) => updateDoc(chatRef(uid, chatId), { pinned })
export const setArchived = (uid: string, chatId: string, archived: boolean) =>
  updateDoc(chatRef(uid, chatId), { archived, ...(archived ? { pinned: false } : {}) })
export const setFolder = (uid: string, chatId: string, folder: string | null) =>
  updateDoc(chatRef(uid, chatId), { folder: folder?.trim().slice(0, 40) || null })

/** Ensures a chat doc exists (e.g. when a user renames a chat before sending anything). */
export const ensureChat = (uid: string, chatId: string) =>
  setDoc(chatRef(uid, chatId), { title: 'New chat', createdAt: Timestamp.now(), updatedAt: Timestamp.now() }, { merge: true })

// ------------------------------------------------------------------ grouping for the sidebar

export interface ChatGroup {
  key: string
  label: string
  chats: Chat[]
}

export function groupChats(chats: Chat[], now = new Date()): ChatGroup[] {
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const day = 86_400_000
  const groups = new Map<string, ChatGroup>()
  const add = (key: string, label: string, c: Chat) => {
    if (!groups.has(key)) groups.set(key, { key, label, chats: [] })
    groups.get(key)!.chats.push(c)
  }
  const live = chats.filter((c) => !c.archived)
  for (const c of live.filter((c) => c.pinned)) add('pinned', 'Pinned', c)
  const folders = [...new Set(live.filter((c) => !c.pinned && c.folder).map((c) => c.folder!))].sort((a, b) => a.localeCompare(b))
  for (const f of folders) for (const c of live.filter((c) => !c.pinned && c.folder === f)) add(`folder:${f}`, f, c)
  for (const c of live.filter((c) => !c.pinned && !c.folder)) {
    const t = c.updatedAt.getTime()
    if (t >= startOfToday) add('today', 'Today', c)
    else if (t >= startOfToday - day) add('yesterday', 'Yesterday', c)
    else if (t >= startOfToday - 7 * day) add('week', 'Previous 7 days', c)
    else if (t >= startOfToday - 30 * day) add('month', 'Previous 30 days', c)
    else add('older', 'Older', c)
  }
  const archived = chats.filter((c) => c.archived)
  if (archived.length) groups.set('archived', { key: 'archived', label: 'Archived', chats: archived })
  return [...groups.values()]
}

export function searchChats(chats: Chat[], q: string): Chat[] {
  const terms = q.toLowerCase().split(/\s+/).filter(Boolean)
  if (!terms.length) return chats
  return chats.filter((c) => {
    const hay = `${c.title.toLowerCase()} ${c.folder?.toLowerCase() ?? ''} ${c.searchText}`
    return terms.every((t) => hay.includes(t))
  })
}
