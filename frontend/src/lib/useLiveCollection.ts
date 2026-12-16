import { collection, limit, onSnapshot, orderBy, query, Timestamp, type DocumentData } from 'firebase/firestore'
import { useEffect, useState } from 'react'
import { db } from './firebase'

function plain(data: DocumentData): DocumentData {
  const out: DocumentData = {}
  for (const [k, v] of Object.entries(data)) out[k] = v instanceof Timestamp ? v.toDate().toISOString() : v
  return out
}

/**
 * Live, bounded view of users/{uid}/{name}, newest first.
 * Firestore pushes changes over one multiplexed connection, so the backend sees no read traffic
 * and the UI updates within ~100 ms of a tool write instead of waiting for a poll.
 */
export function useLiveCollection<T>(uid: string | undefined, name: string, max = 50) {
  const [rows, setRows] = useState<T[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!uid) return
    const q = query(collection(db, 'users', uid, name), orderBy('createdAt', 'desc'), limit(max))
    return onSnapshot(
      q,
      (snap) => {
        setRows(snap.docs.map((d) => ({ id: d.id, ...plain(d.data()) }) as T))
        setError(null)
      },
      (err) => setError(err.message),
    )
  }, [uid, name, max])

  return { rows, error }
}
