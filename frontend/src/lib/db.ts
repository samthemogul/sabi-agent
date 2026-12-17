import { connectFirestoreEmulator, initializeFirestore, persistentLocalCache, persistentMultipleTabManager } from 'firebase/firestore'
import { firebaseApp, useEmulators } from './firebase'

// Offline cache: the app opens instantly with last-known data, works offline (reads come from
// IndexedDB, writes are queued) and survives flaky mobile networks.
export const db = initializeFirestore(firebaseApp, {
  localCache: persistentLocalCache({ tabManager: persistentMultipleTabManager() }),
})

if (useEmulators) connectFirestoreEmulator(db, '127.0.0.1', 8080)
