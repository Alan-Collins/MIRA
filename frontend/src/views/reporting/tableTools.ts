// Sorting and filtering primitives shared by every manager reporting table.
//
// The reporting views stack a lot of tables on one page, so the controls over
// them have to behave identically everywhere: the same click cycle on a header,
// the same meaning for a count in a section bar, the same answer to "show me
// this one student". Keeping that logic here (pure, and unit-tested) is what
// stops eight tables drifting into eight slightly different behaviours.

export type SortDirection = 'asc' | 'desc';
export type SortState = { key: string; direction: SortDirection } | null;
export type SortValue = string | number | null | undefined;

/** Header click cycle: unsorted → ascending → descending → unsorted.
 *
 * The third click restores the server's own ordering, which is meaningful in
 * several of these tables (misconceptions arrive ranked by frequency, coverage
 * gaps by reason) and would otherwise be unrecoverable without a reload. */
export function nextSortState(current: SortState, key: string): SortState {
  if (!current || current.key !== key) return { key, direction: 'asc' };
  if (current.direction === 'asc') return { key, direction: 'desc' };
  return null;
}

function isBlank(value: SortValue): boolean {
  return value === null || value === undefined || value === '';
}

function compare(a: SortValue, b: SortValue): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' });
}

/** Sort a copy of `rows`, reading each row's value for the active column.
 *
 * Blanks always sort last, in both directions: a missing value is unknown
 * rather than smallest, and a manager sorting descending to find the worst-off
 * rows should not have to scroll past a block of dashes to reach them. */
export function sortRows<T>(
  rows: T[],
  sort: SortState,
  accessor: (row: T, key: string) => SortValue,
): T[] {
  if (!sort) return rows;
  const direction = sort.direction === 'asc' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const left = accessor(a, sort.key);
    const right = accessor(b, sort.key);
    if (isBlank(left) && isBlank(right)) return 0;
    if (isBlank(left)) return 1;
    if (isBlank(right)) return -1;
    return compare(left, right) * direction;
  });
}

/** The student a page-level filter is narrowed to, under both of its names.
 *
 * Both are carried because the reporting payloads disagree about what belongs
 * in a row's `user_id`: the objective analytics put the **username** there
 * (`analytics_service.py` resolves the numeric id to `user.username` before
 * building the row), while other payloads put the numeric `users.id`. A filter
 * that knew only one convention matched nothing at all in the other's tables. */
export type StudentFilter = { userId: string; username: string };

/** Page-level filters, applied across every table in a reporting section. */
export type ReportFilters = {
  /** The selected student, or `null` for all of them. */
  student: StudentFilter | null;
  /** A mastery status, or `'all'`. */
  status: string;
};

export const NO_REPORT_FILTERS: ReportFilters = { student: null, status: 'all' };

export function filtersActive(filters: ReportFilters): boolean {
  return filters.student !== null || filters.status !== 'all';
}

/** The fields a page-level filter can read, all optional by design. */
export type FilterableRow = {
  user_id?: string | null;
  username?: string | null;
  current_status?: string | null;
  /** Every status the row can be found under, where one row holds several at
   *  once (criterion progress *and* an open misconception). Wins over
   *  `current_status` when present. */
  statuses?: string[] | null;
};

/** Does this row name the selected student, under either naming convention?
 *
 * A row carrying no student field at all matches: aggregate tables (per
 * objective, per exercise) have no student column, and emptying those would
 * report a gap in the data that does not exist. */
function namesStudent(row: FilterableRow, student: StudentFilter): boolean {
  const keys = [row.user_id, row.username].filter((v) => v != null).map(String);
  if (keys.length === 0) return true;
  return keys.some((key) => key === student.userId || key === student.username);
}

/** Narrow per-student rows to the selected student and/or status.
 *
 * A row missing the field a filter names is left alone rather than dropped —
 * see `namesStudent` for why.
 *
 * Constrained to `object`, deliberately not to `FilterableRow`. Every property
 * of `FilterableRow` is optional, which makes it a *weak type*: `T extends
 * FilterableRow` is rejected for exactly the aggregate rows this function is
 * documented to accept, because they share no property with it. */
export function filterRows<T extends object>(rows: T[], filters: ReportFilters): T[] {
  if (!filtersActive(filters)) return rows;
  return rows.filter((candidate) => {
    const row = candidate as FilterableRow;
    if (filters.student !== null && !namesStudent(row, filters.student)) {
      return false;
    }
    if (filters.status !== 'all') {
      if (row.statuses != null) {
        if (!row.statuses.includes(filters.status)) return false;
      } else if (row.current_status != null && row.current_status !== filters.status) {
        return false;
      }
    }
    return true;
  });
}

/** The count shown in a collapsed section's header bar.
 *
 * Collapsed sections are the only thing on the page, so this string carries the
 * whole "is it worth opening" decision — including whether a filter is why a
 * table looks thin. */
export function countLabel(count: number, totalCount: number): string {
  if (count !== totalCount) return `${count} of ${totalCount}`;
  if (count === 0) return 'empty';
  return count === 1 ? '1 row' : `${count} rows`;
}

/** The statuses a manager can filter by: criterion progress in rubric order,
 *  then misconception, which a row can hold alongside any of them. */
export const MASTERY_STATUSES = [
  'mastered',
  'partial',
  'struggling',
  'not_observed',
  'misconception',
] as const;

export function humanizeStatus(status: string): string {
  return status.replaceAll('_', ' ');
}
