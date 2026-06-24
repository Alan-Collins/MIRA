import { describe, it, expect } from 'vitest';
import { groupByCalendarDay } from './historyGrouping';

describe('groupByCalendarDay', () => {
  it('buckets entries by local calendar day, newest day first', () => {
    const entries = [
      { conv_id: 'a', created_at: '2026-06-02T15:00:00Z' },
      { conv_id: 'b', created_at: '2026-06-02T12:00:00Z' },
      { conv_id: 'c', created_at: '2026-05-20T12:00:00Z' },
    ];
    const groups = groupByCalendarDay(entries);
    expect(groups).toHaveLength(2);
    expect(groups[0].entries.map((e) => e.conv_id)).toEqual(['a', 'b']);
    expect(groups[1].entries.map((e) => e.conv_id)).toEqual(['c']);
    // Newest day sorts before the older one.
    expect(groups[0].key > groups[1].key).toBe(true);
  });

  it('returns no groups for an empty list', () => {
    expect(groupByCalendarDay([])).toEqual([]);
  });
});
