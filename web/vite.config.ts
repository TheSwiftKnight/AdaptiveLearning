import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'

export default defineConfig({
  publicDir: fileURLToPath(new URL('../content', import.meta.url)),
  server: { fs: { allow: ['..'] } },
})
