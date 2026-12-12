import { build, preview } from 'vite'

// Build the real website, with isolated demo-only settings. Never use a real DB or tester log.
await build({
  mode: 'integration',
  define: Object.fromEntries(Object.entries({
    VITE_USE_EMULATOR: 'true', VITE_FIREBASE_PROJECT_ID: 'demo-shape-hunt',
    VITE_FIREBASE_DATABASE_URL: 'https://demo-shape-hunt-default-rtdb.firebaseio.com',
    VITE_FIREBASE_API_KEY: 'demo-key', VITE_FIREBASE_APP_ID: 'demo-app', VITE_TESTER_LOG_URL: '',
  }).map(([key, value]) => [`import.meta.env.${key}`, JSON.stringify(value)])),
  build: { outDir: 'dist-e2e' },
})
await preview({ build: { outDir: 'dist-e2e' }, preview: { host: '127.0.0.1', port: 4173, strictPort: true } })
console.log('Built LR integration preview: http://127.0.0.1:4173/test?inspect=1')
