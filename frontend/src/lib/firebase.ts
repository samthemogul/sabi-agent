import { initializeApp } from 'firebase/app'
import { connectAuthEmulator, getAuth, GoogleAuthProvider } from 'firebase/auth'

const env = import.meta.env
export const useEmulators = env.VITE_USE_EMULATORS === 'true'

export const firebaseApp = initializeApp({
  // In emulator mode only projectId matters; the "demo-" prefix guarantees nothing touches production.
  apiKey: env.VITE_FIREBASE_API_KEY || 'demo-api-key',
  authDomain: env.VITE_FIREBASE_AUTH_DOMAIN || 'demo-sabi.firebaseapp.com',
  projectId: env.VITE_FIREBASE_PROJECT_ID || 'demo-sabi',
  appId: env.VITE_FIREBASE_APP_ID || undefined,
})

// Auth only: the sign-in screen loads without Firestore (see db.ts, loaded with the chat app).
export const auth = getAuth(firebaseApp)
export const googleProvider = new GoogleAuthProvider()

if (useEmulators) connectAuthEmulator(auth, 'http://127.0.0.1:9099', { disableWarnings: true })
