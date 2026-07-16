import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
const BACKEND = 'http://localhost:8765';

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    proxy: {
      '/auth': BACKEND,
      '/banner': BACKEND,
      '/conversations': BACKEND,
      '/course-templates': BACKEND,
      '/courses': BACKEND,
      '/exercises': BACKEND,
      '/export': BACKEND,
      '/lti': BACKEND,
      '/manager': BACKEND,
      '/me': BACKEND,
      '/mentor': BACKEND,
      '/users': BACKEND,
      // WebSocket upgrades need ws:true; a plain string target only proxies HTTP.
      '/ws': { target: BACKEND, ws: true },
    },
  },
  // Vitest's `test` field isn't in vite 8's (rolldown) UserConfig types, and
  // importing defineConfig from 'vitest/config' clashes on the plugin type.
  // @ts-expect-error -- valid Vitest config; type augmentation is unavailable here
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    coverage: {
      provider: 'v8',
      reporter: ['text', 'lcov'],
      include: ['src/lib/**', 'src/hooks/**', 'src/components/**'],
      exclude: ['src/test/**'],
    },
  },
})
