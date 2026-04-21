/**
 * Contract test: every API path prefix used by frontend fetch() calls must
 * appear in the Vite dev-server proxy table.  Without a proxy entry, Vite
 * returns its own HTML shell instead of forwarding to the FastAPI backend,
 * which produces "Unexpected token '<'" JSON parse errors at runtime.
 *
 * When you add a new fetch('/some-prefix/...') in a view, add the prefix here.
 */
import { readFileSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { describe, it, expect } from 'vitest';

const __dirname = dirname(fileURLToPath(import.meta.url));
const configText = readFileSync(join(__dirname, '../../vite.config.ts'), 'utf-8');

const EXPECTED_PROXY_PATHS = ['/auth', '/exercises', '/users'];

describe('vite.config.ts proxy', () => {
  it.each(EXPECTED_PROXY_PATHS)('proxies %s to the backend', (path) => {
    expect(configText).toContain(`'${path}': BACKEND`);
  });
});
