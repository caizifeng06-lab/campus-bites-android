import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Only the local lab has an upstream. The public build has no network integration.
export default defineConfig(({ mode, command }) => ({
  base: './',
  plugins: [vue()],
  define: { __LAB__: JSON.stringify(mode === 'lab' && command === 'serve') },
  server: {
    host: '127.0.0.1',
    strictPort: true,
    proxy:
      mode === 'lab'
        ? {
            '^/_lab/(?:v1/(?:login|logout|catalog|changes(?:/[a-f0-9-]{36}(?:/review)?)?)|v2/(?:bootstrap|media/[A-Za-z0-9_-]+/[0-9]+/[a-f0-9]{64}))(?:[?]|$)':
              { target: 'http://127.0.0.1:18765', rewrite: (p) => p.slice(5) },
          }
        : undefined,
  },
}))
