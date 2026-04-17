import { describe, it, expect } from 'vitest';
import { computeDiff } from './diff';

describe('computeDiff', () => {
  it('returns empty array for two empty inputs', () => {
    expect(computeDiff([], [])).toEqual([]);
  });

  it('returns all ctx ops when old and new are identical', () => {
    const lines = ['a', 'b', 'c'];
    const result = computeDiff(lines, lines);
    expect(result).toEqual([
      { type: 'ctx', line: 'a' },
      { type: 'ctx', line: 'b' },
      { type: 'ctx', line: 'c' },
    ]);
  });

  it('returns all add ops when old is empty', () => {
    const result = computeDiff([], ['x', 'y']);
    expect(result).toEqual([
      { type: 'add', line: 'x' },
      { type: 'add', line: 'y' },
    ]);
  });

  it('returns all del ops when new is empty', () => {
    const result = computeDiff(['x', 'y'], []);
    expect(result).toEqual([
      { type: 'del', line: 'x' },
      { type: 'del', line: 'y' },
    ]);
  });

  it('correctly marks an added line in the middle', () => {
    const result = computeDiff(['a', 'c'], ['a', 'b', 'c']);
    expect(result).toEqual([
      { type: 'ctx', line: 'a' },
      { type: 'add', line: 'b' },
      { type: 'ctx', line: 'c' },
    ]);
  });

  it('correctly marks a deleted line in the middle', () => {
    const result = computeDiff(['a', 'b', 'c'], ['a', 'c']);
    expect(result).toEqual([
      { type: 'ctx', line: 'a' },
      { type: 'del', line: 'b' },
      { type: 'ctx', line: 'c' },
    ]);
  });

  it('handles a replacement: one del followed by one add', () => {
    const result = computeDiff(['old'], ['new']);
    expect(result).toEqual([
      { type: 'del', line: 'old' },
      { type: 'add', line: 'new' },
    ]);
  });

  it('produces ctx ops for lines surrounding a change', () => {
    const result = computeDiff(['pre', 'old', 'post'], ['pre', 'new', 'post']);
    expect(result).toEqual([
      { type: 'ctx', line: 'pre' },
      { type: 'del', line: 'old' },
      { type: 'add', line: 'new' },
      { type: 'ctx', line: 'post' },
    ]);
  });

  it('handles completely different content (no LCS)', () => {
    const result = computeDiff(['a', 'b'], ['c', 'd']);
    expect(result.filter((op) => op.type === 'del').length).toBe(2);
    expect(result.filter((op) => op.type === 'add').length).toBe(2);
    expect(result.filter((op) => op.type === 'ctx').length).toBe(0);
  });

  it('preserves line content exactly including whitespace', () => {
    const result = computeDiff(['  indented'], ['  indented']);
    expect(result[0].line).toBe('  indented');
  });

  it('treats lines differing only by case as distinct', () => {
    const result = computeDiff(['Hello'], ['hello']);
    expect(result).toEqual([
      { type: 'del', line: 'Hello' },
      { type: 'add', line: 'hello' },
    ]);
  });

  it('invariant: ctx+add count equals newLines.length', () => {
    const oldLines = ['a', 'b', 'c', 'd'];
    const newLines = ['a', 'x', 'c', 'y', 'z'];
    const result = computeDiff(oldLines, newLines);
    const ctxAndAdd = result.filter((op) => op.type === 'ctx' || op.type === 'add').length;
    expect(ctxAndAdd).toBe(newLines.length);
  });

  it('invariant: ctx+del count equals oldLines.length', () => {
    const oldLines = ['a', 'b', 'c', 'd'];
    const newLines = ['a', 'x', 'c', 'y', 'z'];
    const result = computeDiff(oldLines, newLines);
    const ctxAndDel = result.filter((op) => op.type === 'ctx' || op.type === 'del').length;
    expect(ctxAndDel).toBe(oldLines.length);
  });

  it('handles single-line inputs that match', () => {
    expect(computeDiff(['same'], ['same'])).toEqual([{ type: 'ctx', line: 'same' }]);
  });

  it('handles multiple additions at the end', () => {
    const result = computeDiff(['a'], ['a', 'b', 'c']);
    expect(result).toEqual([
      { type: 'ctx', line: 'a' },
      { type: 'add', line: 'b' },
      { type: 'add', line: 'c' },
    ]);
  });
});
