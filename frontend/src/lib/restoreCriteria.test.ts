import { describe, it, expect } from 'vitest';
import { restoreRemovedCriteria } from './restoreCriteria';

type Row = { criterion_uid?: string; label: string };

const ORDER = ['a', 'b', 'c'];
const A: Row = { criterion_uid: 'a', label: 'A' };
const B: Row = { criterion_uid: 'b', label: 'B' };
const C: Row = { criterion_uid: 'c', label: 'C' };

describe('restoreRemovedCriteria', () => {
  it('puts a removed criterion back where it came from', () => {
    expect(restoreRemovedCriteria([A, C], ORDER, [B])).toEqual([A, B, C]);
  });

  it('restores the first criterion to the front', () => {
    expect(restoreRemovedCriteria([B, C], ORDER, [A])).toEqual([A, B, C]);
  });

  it('restores the last criterion to the end', () => {
    expect(restoreRemovedCriteria([A, B], ORDER, [C])).toEqual([A, B, C]);
  });

  it('restores several at once, keeping their original relative order', () => {
    expect(restoreRemovedCriteria([B], ORDER, [C, A])).toEqual([A, B, C]);
  });

  it('restores every criterion when all were removed', () => {
    expect(restoreRemovedCriteria([], ORDER, [B, A, C])).toEqual([A, B, C]);
  });

  it('keeps edits made to the criteria that stayed', () => {
    const editedA = { criterion_uid: 'a', label: 'A, reworded' };
    expect(restoreRemovedCriteria([editedA, C], ORDER, [B])).toEqual([editedA, B, C]);
  });

  it('leaves a criterion added during the edit after the restored one', () => {
    // The new row has no uid, so it cannot anchor a position — the restored criterion
    // goes back among its siblings rather than after whatever was appended.
    const fresh: Row = { label: 'Brand new' };
    expect(restoreRemovedCriteria([A, fresh], ORDER, [B])).toEqual([A, B, fresh]);
  });

  it('respects a reorder the manager made before removing', () => {
    // C was dragged above A; restoring B still lands it after A, its loaded predecessor.
    expect(restoreRemovedCriteria([C, A], ORDER, [B])).toEqual([C, A, B]);
  });

  it('returns the list untouched when nothing was removed', () => {
    const current = [A, B, C];
    expect(restoreRemovedCriteria(current, ORDER, [])).toEqual(current);
  });

  it('appends a criterion the loaded order does not know about', () => {
    expect(restoreRemovedCriteria([A], ORDER, [{ criterion_uid: 'z', label: 'Z' }]))
      .toEqual([A, { criterion_uid: 'z', label: 'Z' }]);
  });
});
