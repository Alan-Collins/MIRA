import { describe, it, expect } from 'vitest';
import { buildFileTree, countFiles } from './fileTree';
import type { SandboxFile } from './exerciseDataFiles';

function f(name: string, extra: Partial<SandboxFile> = {}): SandboxFile {
  return { name, size_bytes: 1, is_dir: false, uploaded: false, note: '', ...extra };
}

const dir = (name: string) => f(name, { is_dir: true, size_bytes: 0 });

describe('buildFileTree', () => {
  it('keeps top-level entries at the root', () => {
    const tree = buildFileTree([f('a.txt'), f('b.txt')]);
    expect(tree.map((n) => n.label)).toEqual(['a.txt', 'b.txt']);
    expect(tree.every((n) => n.children.length === 0)).toBe(true);
  });

  it('nests a child under its directory and labels it by basename', () => {
    const tree = buildFileTree([dir('data'), f('data/readme.txt')]);
    expect(tree).toHaveLength(1);
    expect(tree[0].label).toBe('data');
    expect(tree[0].is_dir).toBe(true);
    expect(tree[0].children.map((n) => n.label)).toEqual(['readme.txt']);
    // The full relative path is kept for keys, notes and the open() hint.
    expect(tree[0].children[0].path).toBe('data/readme.txt');
  });

  it('nests arbitrarily deep', () => {
    const tree = buildFileTree([
      dir('data'),
      dir('data/2025'),
      dir('data/2025/jan'),
      f('data/2025/jan/sales.csv'),
    ]);
    const leaf = tree[0].children[0].children[0].children[0];
    expect(leaf.label).toBe('sales.csv');
    expect(leaf.path).toBe('data/2025/jan/sales.csv');
    expect(leaf.depth).toBe(3);
  });

  it('sorts each level with directories first, then alphabetically', () => {
    const tree = buildFileTree([
      f('zebra.txt'),
      dir('archive'),
      f('apple.txt'),
      dir('zzz'),
      f('archive/b.txt'),
      f('archive/a.txt'),
    ]);
    expect(tree.map((n) => n.label)).toEqual(['archive', 'zzz', 'apple.txt', 'zebra.txt']);
    expect(tree[0].children.map((n) => n.label)).toEqual(['a.txt', 'b.txt']);
  });

  it('synthesises a missing intermediate directory rather than dropping the file', () => {
    // Defensive: the probe always emits parents, but a truncated listing must not
    // make a file vanish from the panel.
    const tree = buildFileTree([f('data/2025/sales.csv')]);
    expect(tree.map((n) => n.label)).toEqual(['data']);
    expect(tree[0].is_dir).toBe(true);
    expect(tree[0].children[0].label).toBe('2025');
    expect(tree[0].children[0].children[0].label).toBe('sales.csv');
  });

  it('carries size, note and uploaded through to the node', () => {
    const tree = buildFileTree([
      f('orders.csv', { size_bytes: 2048, note: 'One row per order', uploaded: true }),
    ]);
    expect(tree[0].size_bytes).toBe(2048);
    expect(tree[0].note).toBe('One row per order');
    expect(tree[0].uploaded).toBe(true);
  });

  it('ignores empty and trailing-slash path noise', () => {
    const tree = buildFileTree([f(''), dir('data/'), f('data/a.txt')]);
    expect(tree.map((n) => n.label)).toEqual(['data']);
    expect(tree[0].children.map((n) => n.label)).toEqual(['a.txt']);
  });
});

describe('countFiles', () => {
  it('counts files at every level and excludes directories', () => {
    const files = [dir('data'), dir('data/2025'), f('data/2025/a.csv'), f('top.txt')];
    expect(countFiles(files)).toBe(2);
  });

  it('is zero for a directory-only listing', () => {
    expect(countFiles([dir('empty')])).toBe(0);
  });
});
