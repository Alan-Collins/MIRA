import { describe, expect, it } from 'vitest';
import { snapshotIndexForMessage } from './codeSnapshots';
import type { CodeSnapshot } from './protocol';

function snap(ts: string): CodeSnapshot {
  return { language: 'python', content: `code@${ts}`, ts };
}

describe('snapshotIndexForMessage', () => {
  const snapshots = [
    snap('2026-01-01T00:00:00.000Z'),
    snap('2026-01-01T00:01:00.000Z'),
    snap('2026-01-01T00:02:00.000Z'),
  ];

  it('returns the snapshot with the exact timestamp', () => {
    expect(snapshotIndexForMessage(snapshots, '2026-01-01T00:01:00.000Z')).toBe(1);
  });

  it('returns the latest snapshot at or before a between-snapshots message', () => {
    expect(snapshotIndexForMessage(snapshots, '2026-01-01T00:01:30.000Z')).toBe(1);
  });

  it('returns the last snapshot for a message after all snapshots', () => {
    expect(snapshotIndexForMessage(snapshots, '2026-01-01T09:00:00.000Z')).toBe(2);
  });

  it('returns -1 for a message before any snapshot', () => {
    expect(snapshotIndexForMessage(snapshots, '2025-12-31T23:59:59.000Z')).toBe(-1);
  });

  it('returns -1 when there are no snapshots', () => {
    expect(snapshotIndexForMessage([], '2026-01-01T00:01:00.000Z')).toBe(-1);
  });

  it('is order-independent', () => {
    const shuffled = [snapshots[2], snapshots[0], snapshots[1]];
    // 00:01:30 resolves to the 00:01:00 snapshot, which is at index 2 in the shuffled array.
    expect(snapshotIndexForMessage(shuffled, '2026-01-01T00:01:30.000Z')).toBe(2);
  });
});
