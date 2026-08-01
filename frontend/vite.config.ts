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
    // The heaviest render-and-assert specs (ExerciseConfigView, CourseConfigView)
    // take ~1.4 s each when the machine is idle and ~2.6 s under load, leaving
    // under 2x headroom against Vitest's 5 s default. A transient co-tenant
    // (Docker Desktop, a concurrent backend run) was enough to push whichever
    // heavy file it overlapped past the line, which read as random flakiness.
    // These tests have no real hang mode, so a generous ceiling costs nothing on
    // a green run and removes the failure class.
    testTimeout: 20000,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'lcov'],
      include: ['src/lib/**', 'src/hooks/**', 'src/components/**'],
      exclude: ['src/test/**'],
    },
  },
})
