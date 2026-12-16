import { useConversation } from '@elevenlabs/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { collection, getDocs, limit, orderBy, query } from 'firebase/firestore'
import { api } from '../api'
import { db } from './firebase'
import { languageByCode, voiceGreeting, type LanguageCode } from './languages'

export const AGENT_ID = (import.meta.env.VITE_ELEVENLABS_AGENT_ID as string | undefined) || undefined

export type ChatItem =
  | { kind: 'text'; id: string; role: 'user' | 'agent'; text: string; via: 'text' | 'voice' }
  | { kind: 'tool'; id: string; callId: string; tool: string; ok: boolean; result?: Record<string, unknown>; error?: string }
  | { kind: 'notice'; id: string; text: string; tone: 'info' | 'error' }

export type Mode = 'idle' | 'text' | 'voice'

const uid = () => Math.random().toString(36).slice(2, 10)
const newChatId = () => crypto.randomUUID().replace(/-/g, '')

interface Stored {
  items: ChatItem[]
  language: LanguageCode
  chatId: string
}

// Per-account key so two people sharing a phone never see each other's chat.
const storageKey = (userId: string) => `sabi.chat.v2.${userId}`

function loadStored(userId: string): Stored {
  try {
    const raw = localStorage.getItem(storageKey(userId))
    if (raw) {
      const s = JSON.parse(raw) as Partial<Stored>
      return { items: s.items ?? [], language: s.language ?? 'auto', chatId: s.chatId ?? newChatId() }
    }
  } catch {
    /* storage unavailable: start fresh */
  }
  return { items: [], language: 'auto', chatId: newChatId() }
}

/** Tool results arrive as a JSON string; webhook tools wrap them in {ok, result|error}, MCP in {content:[{text}]}. */
function parseToolResult(raw: string): { ok: boolean; result?: Record<string, unknown>; error?: string } {
  try {
    let data = JSON.parse(raw)
    if (Array.isArray(data?.content) && typeof data.content[0]?.text === 'string') {
      try {
        data = JSON.parse(data.content[0].text)
      } catch {
        return { ok: !data.isError, error: data.isError ? data.content[0].text : undefined }
      }
    }
    if (typeof data?.ok === 'boolean') return { ok: data.ok, result: data.result, error: data.error }
    return { ok: true, result: data }
  } catch {
    return { ok: true }
  }
}

/** Compact transcript handed to a new session so text ⇄ voice switches keep context. */
function historyFor(items: ChatItem[]): string {
  const lines = items.slice(-24).flatMap((i) => {
    if (i.kind === 'text') return [`${i.role === 'user' ? 'User' : 'Sabi'}: ${i.text}`]
    if (i.kind === 'tool') return [`[tool ${i.tool} ${i.ok ? 'succeeded' : `failed: ${i.error ?? ''}`}]`]
    return []
  })
  const text = lines.join('\n')
  return text.length > 3500 ? '…' + text.slice(-3500) : text || '(none)'
}

/** e.g. "Monday, 14 December 2026, 19:05 (Africa/Lagos, UTC+01:00)" so the agent can resolve weekdays. */
function localTime(): string {
  const now = new Date()
  const when = now.toLocaleString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' })
  const off = -now.getTimezoneOffset()
  const sign = off >= 0 ? '+' : '-'
  const hh = String(Math.floor(Math.abs(off) / 60)).padStart(2, '0')
  const mm = String(Math.abs(off) % 60).padStart(2, '0')
  return `${when} (${Intl.DateTimeFormat().resolvedOptions().timeZone}, UTC${sign}${hh}:${mm})`
}

export function useSabiChat(userId: string) {
  const stored = useRef(loadStored(userId)).current
  const [items, setItems] = useState<ChatItem[]>(stored.items)
  const [language, setLanguageState] = useState<LanguageCode>(stored.language)
  const [chatId, setChatId] = useState(stored.chatId)
  const [mode, setMode] = useState<Mode>('idle')
  const [waiting, setWaiting] = useState(false)

  const itemsRef = useRef(items)
  itemsRef.current = items
  const pending = useRef<string[]>([]) // typed before the session was connected
  const nextStart = useRef<Exclude<Mode, 'idle'> | null>(null) // session to open once the current one has closed

  const push = useCallback((item: ChatItem) => setItems((prev) => [...prev, item]), [])

  const fillToolFromLog = useCallback(async (callId: string, tool: string) => {
    try {
      // Fallback when ElevenLabs didn't send the full tool payload: read our own activity log.
      const snap = await getDocs(query(collection(db, 'users', userId, 'activity'), orderBy('createdAt', 'desc'), limit(5)))
      const row = snap.docs.map((d) => d.data()).find((r) => r.tool === tool)
      if (!row) return
      setItems((prev) =>
        prev.map((i) =>
          i.kind === 'tool' && i.callId === callId && !i.result && !i.error
            ? { ...i, ok: row.success, result: row.result ?? undefined, error: row.error ?? undefined }
            : i,
        ),
      )
    } catch {
      /* card stays minimal */
    }
  }, [userId])

  const conversation = useConversation({
    onMessage: (m) => {
      const role = m.role ?? (m.source === 'ai' ? 'agent' : 'user')
      if (role === 'agent') {
        setWaiting(false)
      } else {
        // Our own typed messages are already in the list; only voice transcripts are new.
        const last = [...itemsRef.current].reverse().find((i) => i.kind === 'text' && i.role === 'user')
        if (last && last.kind === 'text' && last.text.trim() === m.message.trim()) return
      }
      if (!m.message?.trim()) return
      push({ kind: 'text', id: uid(), role, text: m.message, via: nextModeRef.current === 'voice' ? 'voice' : 'text' })
    },
    onAgentToolResponse: (t) => {
      const full = 'full_tool_result' in t ? (t.full_tool_result as string) : undefined
      const parsed = full ? parseToolResult(full) : { ok: !t.is_error }
      setItems((prev) => {
        const idx = prev.findIndex((i) => i.kind === 'tool' && i.callId === t.tool_call_id)
        const card: ChatItem = { kind: 'tool', id: uid(), callId: t.tool_call_id, tool: t.tool_name, ...parsed }
        if (idx === -1) return [...prev, card]
        const next = [...prev]
        next[idx] = { ...card, id: prev[idx].id }
        return next
      })
      if (!full) void fillToolFromLog(t.tool_call_id, t.tool_name)
    },
    onConnect: () => {
      for (const text of pending.current.splice(0)) conversation.sendUserMessage(text)
    },
    onDisconnect: () => {
      setWaiting(false)
      const queued = nextStart.current
      nextStart.current = null
      setMode('idle')
      if (queued) setTimeout(() => void open(queued), 50)
    },
    onError: (message) => {
      setWaiting(false)
      push({ kind: 'notice', id: uid(), text: `Connection problem: ${String(message)}`, tone: 'error' })
    },
  })

  const nextModeRef = useRef<Mode>('idle')
  nextModeRef.current = mode

  const open = useCallback(
    async (target: Exclude<Mode, 'idle'>) => {
      if (!AGENT_ID) return
      setMode(target)
      // Signed, short-lived token tying this conversation to this user. Passed as a `secret__`
      // variable: ElevenLabs puts it in the tool request header and never shows it to the LLM.
      let sessionToken: string
      try {
        sessionToken = (await api.createSession(chatId)).session_token
      } catch (e) {
        setMode('idle')
        setWaiting(false)
        pending.current = []
        push({ kind: 'notice', id: uid(), text: `Couldn’t start a session: ${(e as Error).message}`, tone: 'error' })
        return
      }
      conversation.startSession({
        agentId: AGENT_ID,
        textOnly: target === 'text',
        ...(target === 'voice' ? { connectionType: 'webrtc' as const } : {}),
        dynamicVariables: {
          preferred_language: languageByCode(language).promptName,
          chat_history: historyFor(itemsRef.current),
          local_time: localTime(),
          // Text chats: no opener, Sabi waits for the user. Voice: a short, varied hello.
          greeting: target === 'voice' ? voiceGreeting(language, itemsRef.current.length > 0) : '',
          secret__session_token: sessionToken,
        },
      })
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [language, chatId],
  )

  const send = useCallback(
    (raw: string) => {
      const text = raw.trim()
      if (!text) return
      push({ kind: 'text', id: uid(), role: 'user', text, via: 'text' })
      if (!AGENT_ID) {
        push({ kind: 'notice', id: uid(), text: 'The voice agent isn’t configured yet (VITE_ELEVENLABS_AGENT_ID).', tone: 'error' })
        return
      }
      setWaiting(true)
      if (conversation.status === 'connected') {
        conversation.sendUserMessage(text)
      } else {
        pending.current.push(text)
        if (conversation.status !== 'connecting') void open('text')
      }
    },
    [conversation, open, push],
  )

  const startVoice = useCallback(async () => {
    if (!AGENT_ID) {
      push({ kind: 'notice', id: uid(), text: 'The voice agent isn’t configured yet (VITE_ELEVENLABS_AGENT_ID).', tone: 'error' })
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((t) => t.stop())
    } catch {
      push({ kind: 'notice', id: uid(), text: 'Allow microphone access to talk to Sabi.', tone: 'error' })
      return
    }
    if (conversation.status === 'connected' || conversation.status === 'connecting') {
      nextStart.current = 'voice' // reopen with the transcript so far once the text session closes
      conversation.endSession()
    } else {
      void open('voice')
    }
  }, [conversation, open, push])

  const stopVoice = useCallback(() => {
    nextStart.current = null
    conversation.endSession()
  }, [conversation])

  const setLanguage = useCallback(
    (code: LanguageCode) => {
      setLanguageState(code)
      if (conversation.status === 'connected') {
        const name = languageByCode(code).promptName
        conversation.sendContextualUpdate(
          code === 'auto' ? 'The user wants you to follow whatever language they use.' : `The user switched their preferred language to ${name}. Reply in ${name} from now on.`,
        )
      }
    },
    [conversation],
  )

  const reset = useCallback(() => {
    nextStart.current = null
    pending.current = []
    if (conversation.status !== 'disconnected') conversation.endSession()
    setItems([])
    setChatId(newChatId())
    setWaiting(false)
  }, [conversation])

  useEffect(() => {
    try {
      localStorage.setItem(storageKey(userId), JSON.stringify({ items: items.slice(-200), language, chatId }))
    } catch {
      /* ignore */
    }
  }, [items, language, chatId, userId])

  return {
    items,
    mode,
    waiting,
    language,
    status: conversation.status,
    isSpeaking: conversation.isSpeaking,
    isMuted: conversation.isMuted,
    setMuted: conversation.setMuted,
    getInputVolume: conversation.getInputVolume,
    getOutputVolume: conversation.getOutputVolume,
    send,
    startVoice,
    stopVoice,
    setLanguage,
    reset,
  }
}

export type SabiChat = ReturnType<typeof useSabiChat>
