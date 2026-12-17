import { lazy, Suspense } from 'react'
import { PwaBanners } from './components/PwaBanners'
import { SignIn } from './components/SignIn'
import { useAuth } from './lib/auth'

// Everything behind sign-in is a separate chunk, so the first screen is light on slow networks.
const ChatApp = lazy(() => import('./ChatApp'))
const preloadChatApp = () => void import('./ChatApp')

/** Same markup as the static splash in index.html, so the first paint and React's take-over match. */
function Splash() {
  return (
    <div className="grid min-h-dvh place-items-center px-6 text-center">
      <div className="flex flex-col items-center gap-3">
        <img src="/favicon.svg" alt="Sabi" width={56} height={56} className="size-14 animate-pulse rounded-2xl" />
        <p className="text-sm text-stone-500 dark:text-stone-400">Talk am, Sabi go do am.</p>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <>
      <PwaBanners />
      <Gate />
    </>
  )
}

function Gate() {
  const { user, loading } = useAuth()
  if (loading) return <Splash />
  if (!user) return <SignIn onIntent={preloadChatApp} />
  // key: a different account gets a completely fresh chat state.
  return (
    <Suspense fallback={<Splash />}>
      <ChatApp key={user.uid} userId={user.uid} />
    </Suspense>
  )
}
