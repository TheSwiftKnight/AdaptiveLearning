import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  // Keep existing root configs working; web/ configs from main take precedence.
  const rootEnv = loadEnv(mode, fileURLToPath(new URL('..', import.meta.url)))
  const webEnv = loadEnv(mode, fileURLToPath(new URL('.', import.meta.url)))
  const env = { ...rootEnv, ...webEnv }
  return {
    define: Object.fromEntries(Object.entries(env).map(([key, value]) =>
      [`import.meta.env.${key}`, JSON.stringify(value)])),
    publicDir: fileURLToPath(new URL('../content', import.meta.url)),
    server: { fs: { allow: ['..'] } },
  }
})
