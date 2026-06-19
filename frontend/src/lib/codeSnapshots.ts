import type { CodeSnapshot } from './protocol';

/**
 * Index of the latest snapshot taken at or before `messageTs` — i.e. the code
 * state as of that message. Returns -1 when no snapshot exists at or before it
 * (e.g. messages sent before any code was written).
 *
 * Order-independent: snapshots are compared by their ISO-8601 `ts`, which sorts
 * chronologically, so the result does not depend on array ordering.
 */
export function snapshotIndexForMessage(snapshots: CodeSnapshot[], messageTs: string): number {
  let bestIdx = -1;
  let bestTs = '';
  snapshots.forEach((snap, i) => {
    if (snap.ts <= messageTs && snap.ts >= bestTs) {
      bestTs = snap.ts;
      bestIdx = i;
    }
  });
  return bestIdx;
}
