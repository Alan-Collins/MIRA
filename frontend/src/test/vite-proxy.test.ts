/**
 * Contract test: every API path prefix used by frontend fetch() calls must
 * appear in the Vite dev-server proxy table.  Without a proxy entry, Vite
 * returns its own HTML shell instead of forwarding to the FastAPI backend,
 * which produces "Unexpected token '<'" JSON parse errors at runtime.
 *
 * This test scans literal relative fetch('/some-prefix/...') and fetch(`/some-prefix/...`)
 * calls so new API prefixes are caught automatically.
 */
import { readdirSync, readFileSync, statSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { describe, it, expect } from 'vitest';

const __dirname = dirname(fileURLToPath(import.meta.url));
const frontendRoot = join(__dirname, '../..');
const srcRoot = join(frontendRoot, 'src');
const configText = readFileSync(join(frontendRoot, 'vite.config.ts'), 'utf-8');

const EXTRA_API_PREFIXES = ['/course-templates'];

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    const stat = statSync(path);
    if (stat.isDirectory()) return sourceFiles(path);
    if (!/\.(ts|tsx)$/.test(name)) return [];
    if (/\.test\.(ts|tsx)$/.test(name) || path.includes('/test/')) return [];
    return [path];
  });
}

function firstPathSegment(path: string): string | null {
  const match = path.match(/^\/([^/?#`'"]+)/);
  return match ? `/${match[1]}` : null;
}

function relativeFetchPrefixes(): string[] {
  const prefixes = new Set<string>();
  const fetchPattern = /fetch\(\s*(['"`])([^'"`]*?)\1/g;
  for (const file of sourceFiles(srcRoot)) {
    const text = readFileSync(file, 'utf-8');
    for (const match of text.matchAll(fetchPattern)) {
      const literal = match[2];
      if (!literal.startsWith('/')) continue;
      const prefix = firstPathSegment(literal);
      if (prefix) prefixes.add(prefix);
    }
  }
  for (const prefix of EXTRA_API_PREFIXES) prefixes.add(prefix);
  return [...prefixes].sort();
}

describe('vite.config.ts proxy', () => {
  it.each(relativeFetchPrefixes())('proxies %s to the backend', (path) => {
    expect(configText).toContain(`'${path}': BACKEND`);
  });
});
