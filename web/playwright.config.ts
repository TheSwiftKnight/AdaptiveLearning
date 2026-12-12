import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'

export default defineConfig({
  testDir: './tests/e2e', workers: 1, timeout: 180_000,
  reporter: [['list'], ['html', { open: 'never' }], ['json', { outputFile: fileURLToPath(new URL('./test-results/summary.json', import.meta.url)) }]],
  use: {
    baseURL: 'http://127.0.0.1:4173',
    viewport: { width: 1024, height: 1366 },
    trace: 'retain-on-failure', screenshot: 'only-on-failure',
    channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome',
  },
  webServer: { command: 'node scripts/preview-e2e.mjs', url: 'http://127.0.0.1:4173', reuseExistingServer: false, timeout: 120_000 },
})
