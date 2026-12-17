import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      // 'prompt': a new version waits until the user taps "Update", so a live call is never cut by a reload.
      registerType: 'prompt',
      includeAssets: ['favicon.svg', 'apple-touch-icon.png'],
      manifest: {
        name: 'Sabi — Talk am, Sabi go do am',
        short_name: 'Sabi',
        description: 'Your Nigerian assistant: talk or type in Pidgin, English, Yorùbá, Hausa or Igbo.',
        lang: 'en-NG',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        orientation: 'portrait',
        background_color: '#fafaf9',
        theme_color: '#0f7a4a',
        categories: ['productivity', 'utilities'],
        icons: [
          { src: '/pwa-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/pwa-512.png', sizes: '512x512', type: 'image/png' },
          { src: '/pwa-maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
        shortcuts: [
          { name: 'New chat', short_name: 'New chat', url: '/', icons: [{ src: '/pwa-192.png', sizes: '192x192' }] },
          { name: 'Library', short_name: 'Library', url: '/library', icons: [{ src: '/pwa-192.png', sizes: '192x192' }] },
        ],
      },
      workbox: {
        // App shell only. API, Firestore, Auth and ElevenLabs traffic always goes to the network
        // (Firestore has its own offline cache in IndexedDB).
        globPatterns: ['**/*.{js,css,html,svg,png,woff2}'],
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [/^\/__/, /^\/api\//, /^\/about/, /^\/privacy/, /^\/terms/],
        cleanupOutdatedCaches: true,
        maximumFileSizeToCacheInBytes: 4 * 1024 * 1024,
        importScripts: ['/push-sw.js'],
      },
      devOptions: { enabled: false },
    }),
  ],
  // Code splitting comes from the lazy boundary after sign-in (App.tsx -> ChatApp.tsx): the first
  // screen ships React + Firebase Auth only; Firestore, the voice SDK and Markdown load with the chat.
  // (Manual vendor chunk groups were tried and broke module init order in production. Don't.)
  build: { chunkSizeWarningLimit: 1200 },
})
