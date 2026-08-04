import { describe, expect, it } from 'vitest';
import {
  formatDateRangeCompact,
  formatDateTime,
  isoToLocalInput,
  localInputToIso,
  shiftHourBucketsToTimeZone,
  tzAbbrev,
} from './datetime';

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

describe('formatDateRangeCompact', () => {
  const TZ = 'America/New_York';

  it('renders a same-year range with the year only on the end date', () => {
    expect(
      formatDateRangeCompact('2026-09-01T12:00:00+00:00', '2026-12-12T12:00:00+00:00', TZ),
    ).toBe('Sep 1 → Dec 12 26');
  });

  it('does not zero-pad single-digit days', () => {
    expect(
      formatDateRangeCompact('2026-09-05T12:00:00+00:00', '2026-09-09T12:00:00+00:00', TZ),
    ).toBe('Sep 5 → Sep 9 26');
  });

  it('repeats the year on the start date when the range crosses a year boundary', () => {
    expect(
      formatDateRangeCompact('2026-12-28T12:00:00+00:00', '2027-01-15T12:00:00+00:00', TZ),
    ).toBe('Dec 28 26 → Jan 15 27');
  });

  it('carries the year on the start date when there is no end date', () => {
    expect(formatDateRangeCompact('2026-09-01T12:00:00+00:00', null, TZ)).toBe(
      'Sep 1 26 → not set',
    );
  });

  it('shows "not set" for a missing start date', () => {
    expect(formatDateRangeCompact(null, '2026-12-12T12:00:00+00:00', TZ)).toBe(
      'not set → Dec 12 26',
    );
  });

  it('returns null when neither date is set', () => {
    expect(formatDateRangeCompact(null, null, TZ)).toBeNull();
    expect(formatDateRangeCompact('', '', TZ)).toBeNull();
  });

  it('resolves the day in the target timezone, not UTC', () => {
    // 03:00 UTC on Sep 2 is still Sep 1 in New York.
    expect(formatDateRangeCompact('2026-09-02T03:00:00+00:00', null, TZ)).toBe(
      'Sep 1 26 → not set',
    );
  });

  it('treats an unparseable timestamp as unset', () => {
    expect(formatDateRangeCompact('not-a-date', '2026-12-12T12:00:00+00:00', TZ)).toBe(
      'not set → Dec 12 26',
    );
  });
});

describe('tzAbbrev', () => {
  it('returns UTC for the UTC zone', () => {
    expect(tzAbbrev('UTC')).toBe('UTC');
  });

  it('returns a non-empty abbreviation for a named zone', () => {
    expect(tzAbbrev('America/New_York')).toMatch(/\S/);
  });
});

describe('shiftHourBucketsToTimeZone', () => {
  it('is identity for UTC', () => {
    const buckets = [
      { hour: 0, unique_users: 1 },
      { hour: 5, unique_users: 3 },
    ];
    expect(shiftHourBucketsToTimeZone(buckets, 'UTC')).toEqual(buckets);
  });

  it('rotates UTC buckets into a whole-hour-offset zone and re-sorts', () => {
    // Etc/GMT-5 is a fixed UTC+5 zone (the Etc sign is inverted).
    const buckets = [
      { hour: 0, unique_users: 1 },
      { hour: 22, unique_users: 2 },
    ];
    const shifted = shiftHourBucketsToTimeZone(buckets, 'Etc/GMT-5');
    expect(shifted).toEqual([
      { hour: 3, unique_users: 2 }, // 22 + 5 = 27 → 3
      { hour: 5, unique_users: 1 }, // 0 + 5 = 5
    ]);
  });
});
