import { describe, expect, it } from 'vitest';
import { formatDateTime, isoToLocalInput, localInputToIso } from './datetime';

describe('localInputToIso', () => {
  it('attaches the daylight-time offset for a summer date in a DST zone', () => {
    expect(localInputToIso('2026-05-10T12:00', 'America/New_York')).toBe(
      '2026-05-10T12:00:00-04:00',
    );
  });

  it('attaches the standard-time offset for a winter date in a DST zone', () => {
    expect(localInputToIso('2026-01-10T12:00', 'America/New_York')).toBe(
      '2026-01-10T12:00:00-05:00',
    );
  });

  it('uses +00:00 for UTC', () => {
    expect(localInputToIso('2026-05-10T12:00', 'UTC')).toBe('2026-05-10T12:00:00+00:00');
  });

  it('handles half-hour offset zones', () => {
    expect(localInputToIso('2026-05-10T12:00', 'Asia/Kolkata')).toBe(
      '2026-05-10T12:00:00+05:30',
    );
  });

  it('returns null for blank input', () => {
    expect(localInputToIso('', 'America/New_York')).toBeNull();
  });
});

describe('isoToLocalInput', () => {
  it('preserves the wall clock when the offset matches the zone', () => {
    expect(isoToLocalInput('2026-05-10T12:00:00-04:00', 'America/New_York')).toBe(
      '2026-05-10T12:00',
    );
  });

  it('converts a UTC instant into the zone wall clock', () => {
    expect(isoToLocalInput('2026-05-10T16:00:00+00:00', 'America/New_York')).toBe(
      '2026-05-10T12:00',
    );
  });

  it('treats a naive (offset-less) string as UTC', () => {
    expect(isoToLocalInput('2026-05-10T16:00:00', 'America/New_York')).toBe(
      '2026-05-10T12:00',
    );
  });

  it('returns an empty string for null', () => {
    expect(isoToLocalInput(null, 'America/New_York')).toBe('');
  });
});

describe('round trip', () => {
  it('isoToLocalInput ∘ localInputToIso is identity on the wall clock', () => {
    const local = '2026-07-04T09:30';
    const iso = localInputToIso(local, 'America/New_York');
    expect(iso).not.toBeNull();
    expect(isoToLocalInput(iso, 'America/New_York')).toBe(local);
  });
});

describe('formatDateTime', () => {
  it('returns a human-readable string in the zone', () => {
    const out = formatDateTime('2026-05-10T16:00:00+00:00', 'America/New_York');
    expect(out).toContain('2026');
    expect(out).toMatch(/May/);
  });

  it('returns null for empty input', () => {
    expect(formatDateTime(null, 'America/New_York')).toBeNull();
    expect(formatDateTime('', 'America/New_York')).toBeNull();
  });
});
