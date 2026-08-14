import { useMemo, useState } from 'react';
import {
  filterRows,
  nextSortState,
  sortRows,
  type ReportFilters,
  type SortState,
  type SortValue,
} from './tableTools';

export type ReportTable<T> = {
  /** Filtered and sorted, ready to render. */
  rows: T[];
  /** How many survived the filter — the number in the section header. */
  count: number;
  /** How many the server sent, so the header can say "3 of 48". */
  total: number;
  sort: SortState;
  onSort: (key: string) => void;
};

/** Wire one reporting table to the page filters and its own column sort.
 *
 * Every table on these pages needs the same three things, and the filter has to
 * run before the sort so the header count describes what is actually shown.
 * `accessor` must be stable across renders (define it at module scope) — it is
 * a memo dependency.
 *
 * Rows that carry no student or status simply pass the filter untouched; see
 * `filterRows` for why the constraint is `object` rather than `FilterableRow`. */
export function useReportTable<T extends object>(
  rows: T[],
  filters: ReportFilters,
  accessor: (row: T, key: string) => SortValue,
): ReportTable<T> {
  const [sort, setSort] = useState<SortState>(null);
  const filtered = useMemo(() => filterRows(rows, filters), [rows, filters]);
  const sorted = useMemo(() => sortRows(filtered, sort, accessor), [filtered, sort, accessor]);
  return {
    rows: sorted,
    count: filtered.length,
    total: rows.length,
    sort,
    onSort: (key: string) => setSort((current) => nextSortState(current, key)),
  };
}
