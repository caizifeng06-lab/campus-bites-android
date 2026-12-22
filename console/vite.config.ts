import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { labProxy } from './src/routes'

// The default build stays a standalone prototype. Only the explicitly selected
// connected build calls the deployment's same-origin console API.
export default defineConfig(({ mode, command }) => {
  const live = mode === 'live'
  const connected = mode === 'connected' || live
  const lab = mode === 'lab' && command === 'serve'
  return {
    base: './',
    plugins: [
      vue(),
      connected && {
        name: 'console-brand-assets',
        generateBundle() {
          for (const fileName of ['brand.svg', 'scene.svg']) {
            this.emitFile({
              type: 'asset',
              fileName,
              source: readFileSync(new URL('./public/' + fileName, import.meta.url)),
            })
          }
        },
      },
    ],
    define: {
      __SERVICE__: JSON.stringify(lab || connected),
      __CONNECTED__: JSON.stringify(connected),
      __LIVE__: JSON.stringify(live),
    },
    build: {
      outDir: live ? 'dist-live' : connected ? 'dist-connected' : 'dist',
      copyPublicDir: !connected,
    },
    server: {
      host: '127.0.0.1',
      strictPort: true,
      proxy: lab
        ? { [labProxy]: { target: 'http://127.0.0.1:18765', rewrite: (p: string) => p.slice(5) } }
        : undefined,
    },
  }
})
