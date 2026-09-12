import { describe, expect, it } from 'vitest';
import {
  NO_REPORT_FILTERS,
  countLabel,
  filterRows,
  filtersActive,
  nextSortState,
  sortRows,
} from './tableTools';

describe('nextSortState', () => {
  it('sorts ascending on a fresh column', () => {
    expect(nextSortState(null, 'student')).toEqual({ key: 'student', direction: 'asc' });
  });

  it('flips to descending on a second click of the same column', () => {
    expect(nextSortState({ key: 'student', direction: 'asc' }, 'student')).toEqual({
      key: 'student',
      direction: 'desc',
    });
  });

  it('clears the sort on a third click, restoring the server order', () => {
    expect(nextSortState({ key: 'student', direction: 'desc' }, 'student')).toBeNull();
  });

  it('starts ascending again when a different column is clicked', () => {
    expect(nextSortState({ key: 'student', direction: 'desc' }, 'status')).toEqual({
      key: 'status',
      direction: 'asc',
    });
  });
});

type Row = { name: string; count: number | null };

const ROWS: Row[] = [
  { name: 'charlie', count: 2 },
  { name: 'alice', count: 10 },
  { name: 'bob', count: null },
];

const accessor = (row: Row, key: string) => (key === 'name' ? row.name : row.count);

describe('sortRows', () => {
  it('returns the original order when nothing is sorted', () => {
    expect(sortRows(ROWS, null, accessor)).toEqual(ROWS);
  });

  it('does not mutate the source array', () => {
    const source = [...ROWS];
    sortRows(source, { key: 'name', direction: 'asc' }, accessor);
    expect(source).toEqual(ROWS);
  });

  it('sorts strings ascending and descending', () => {
    const asc = sortRows(ROWS, { key: 'name', direction: 'asc' }, accessor);
    expect(asc.map((r) => r.name)).toEqual(['alice', 'bob', 'charlie']);
    const desc = sortRows(ROWS, { key: 'name', direction: 'desc' }, accessor);
    expect(desc.map((r) => r.name)).toEqual(['charlie', 'bob', 'alice']);
  });

  it('sorts numbers numerically, not lexically', () => {
    const asc = sortRows(ROWS, { key: 'count', direction: 'asc' }, accessor);
    expect(asc.map((r) => r.count)).toEqual([2, 10, null]);
  });

  it('keeps blanks last in both directions', () => {
    // A missing value is not "smallest" — it is unknown, and a manager scanning
    // for the worst-off rows should never have to page past a block of dashes.
    const desc = sortRows(ROWS, { key: 'count', direction: 'desc' }, accessor);
    expect(desc.map((r) => r.count)).toEqual([10, 2, null]);
  });

  it('orders embedded numbers naturally', () => {
    const rows = [{ name: 'Exercise 10', count: 0 }, { name: 'Exercise 2', count: 0 }];
    const asc = sortRows(rows, { key: 'name', direction: 'asc' }, accessor);
    expect(asc.map((r) => r.name)).toEqual(['Exercise 2', 'Exercise 10']);
  });
});

describe('filterRows', () => {
  const NICK = { userId: '8', username: 'nick' };

  // The analytics overview puts the *username* in `user_id` (see
  // `_objective_identity` callers in analytics_service.py), while other
  // payloads put the numeric users.id there. A filter that understood only one
  // convention silently emptied every table it was applied to.
  const byUsername = [
    { user_id: 'ana', current_status: 'mastered' },
    { user_id: 'nick', current_status: 'partial' },
    { user_id: 'nick', current_status: 'mastered' },
  ];
  const byNumericId = [
    { user_id: '2', current_status: 'mastered' },
    { user_id: '8', current_status: 'partial' },
    { user_id: '8', current_status: 'mastered' },
  ];

  it('keeps everything when no filter is set', () => {
    expect(filterRows(byUsername, NO_REPORT_FILTERS)).toEqual(byUsername);
  });

  it('narrows to one student when rows key them by username', () => {
    expect(filterRows(byUsername, { student: NICK, status: 'all' })).toHaveLength(2);
  });

  it('narrows to one student when rows key them by numeric id', () => {
    expect(filterRows(byNumericId, { student: NICK, status: 'all' })).toHaveLength(2);
  });

  it('reads a separate username column when user_id is absent', () => {
    const rows = [{ username: 'nick' }, { username: 'ana' }];
    expect(filterRows(rows, { student: NICK, status: 'all' })).toEqual([{ username: 'nick' }]);
  });

  it('narrows to one status', () => {
    expect(filterRows(byUsername, { student: null, status: 'mastered' })).toHaveLength(2);
  });

  it('applies both filters together', () => {
    const result = filterRows(byUsername, { student: NICK, status: 'mastered' });
    expect(result).toEqual([{ user_id: 'nick', current_status: 'mastered' }]);
  });

  it('leaves rows that carry neither field untouched', () => {
    // Aggregate tables (per-objective, per-exercise) have no student or status
    // column; a filter that cannot speak to them must not silently empty them.
    const aggregates = [{ exercise_id: 1 }, { exercise_id: 2 }];
    expect(filterRows(aggregates, { student: NICK, status: 'mastered' })).toHaveLength(2);
  });

  // Mastery and a misconception are not exclusive: a row carrying `statuses`
  // is found under each of them, and its stored `current_status` is ignored.
  it('matches any of the statuses a row names, ahead of its stored status', () => {
    const rows = [
      { user_id: 'ana', current_status: 'misconception', statuses: ['mastered', 'misconception'] },
      { user_id: 'bo', current_status: 'partial', statuses: ['partial'] },
    ];
    expect(filterRows(rows, { student: null, status: 'mastered' }).map((r) => r.user_id)).toEqual(['ana']);
    expect(filterRows(rows, { student: null, status: 'misconception' }).map((r) => r.user_id)).toEqual(['ana']);
  });

  it('drops rows naming a different student under either convention', () => {
    const rows = [{ user_id: '8' }, { user_id: 'nick' }, { username: 'nick' }];
    expect(filterRows(rows, { student: { userId: '3', username: 'ana' }, status: 'all' })).toHaveLength(0);
  });
});

describe('filtersActive', () => {
  it('is false for the empty filter set', () => {
    expect(filtersActive(NO_REPORT_FILTERS)).toBe(false);
  });

  it('is true once either dimension is set', () => {
    expect(filtersActive({ student: { userId: '8', username: 'nick' }, status: 'all' })).toBe(true);
    expect(filtersActive({ student: null, status: 'partial' })).toBe(true);
  });
});

describe('countLabel', () => {
  it('counts rows when nothing is filtered out', () => {
    expect(countLabel(48, 48)).toBe('48 rows');
    expect(countLabel(1, 1)).toBe('1 row');
    expect(countLabel(0, 0)).toBe('empty');
  });

  it('shows the filtered share when rows are hidden', () => {
    expect(countLabel(3, 48)).toBe('3 of 48');
    expect(countLabel(0, 48)).toBe('0 of 48');
  });
});
