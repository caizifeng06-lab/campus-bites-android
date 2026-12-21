import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests',
  testMatch: '*.spec.ts',
  workers: 1,
  timeout: 30000,
  use: {
    channel: process.env.PW_CHANNEL || undefined,
    baseURL: 'http://127.0.0.1:5190',
    viewport: { width: 1440, height: 950 },
    locale: 'zh-CN',
  },
  webServer: [
    { command: 'python lab.py', url: 'http://127.0.0.1:18765/health', timeout: 30000 },
    { command: 'node node_modules/vite/bin/vite.js --port 5190', url: 'http://127.0.0.1:5190' },
    { command: 'node node_modules/vite/bin/vite.js --mode lab --port 5191', url: 'http://127.0.0.1:5191' },
  ],
})
