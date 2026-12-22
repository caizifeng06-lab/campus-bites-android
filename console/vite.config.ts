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
            '^/_lab/(?:v1/(?:login|logout|catalog|menus|changes(?:/[a-f0-9-]{36}(?:/review)?)?)|v2/(?:admin/(?:session|summary|changes(?:/[a-f0-9-]{36})?|users(?:/[A-Za-z0-9_-]{1,128}/access)?|venues|venue-changes(?:/preview|/[a-f0-9-]{36}/review)?|media(?:/[a-f0-9-]{36}/actions)?|review-reports|config(?:/preview|/drafts(?:/[a-f0-9-]{36}(?:/(?:withdraw|review))?)?|/history)?|audit(?:/[a-f0-9-]{36}/revert)?)|reviews/(?:queue|[a-f0-9-]{36}/decide)|media-changes(?:/[a-f0-9-]{36}(?:/withdraw)?)?|bootstrap|media/[A-Za-z0-9_-]+/[0-9]+/[a-f0-9]{64}))(?:[?]|$)':
              { target: 'http://127.0.0.1:18765', rewrite: (p) => p.slice(5) },
          }
        : undefined,
  },
}))
