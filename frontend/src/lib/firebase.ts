import { initializeApp } from 'firebase/app'
import { connectAuthEmulator, getAuth, GoogleAuthProvider } from 'firebase/auth'
import { connectFirestoreEmulator, initializeFirestore, persistentLocalCache, persistentMultipleTabManager } from 'firebase/firestore'

const env = import.meta.env
const useEmulators = env.VITE_USE_EMULATORS === 'true'

export const firebaseApp = initializeApp({
  // In emulator mode only projectId matters; the "demo-" prefix guarantees nothing touches production.
  apiKey: env.VITE_FIREBASE_API_KEY || 'demo-api-key',
  authDomain: env.VITE_FIREBASE_AUTH_DOMAIN || 'demo-sabi.firebaseapp.com',
  projectId: env.VITE_FIREBASE_PROJECT_ID || 'demo-sabi',
  appId: env.VITE_FIREBASE_APP_ID || undefined,
})

export const auth = getAuth(firebaseApp)
export const googleProvider = new GoogleAuthProvider()

// Offline cache: the app opens instantly with last-known data and survives flaky mobile networks.
export const db = initializeFirestore(firebaseApp, {
  localCache: persistentLocalCache({ tabManager: persistentMultipleTabManager() }),
})

if (useEmulators) {
  connectAuthEmulator(auth, 'http://127.0.0.1:9099', { disableWarnings: true })
  connectFirestoreEmulator(db, '127.0.0.1', 8080)
}
