import type { SortState } from '../../views/reporting/tableTools';

type Props = {
  /** Column key, matched against the table's sort state and value accessor. */
  sortKey: string;
  label: string;
  sort: SortState;
  onSort: (key: string) => void;
  /** Right-align, for count columns. */
  numeric?: boolean;
};

/** A column header that sorts its table.
 *
 * `aria-sort` is what makes the sort perceivable to a screen reader — the caret
 * alone is decorative and is hidden from the accessibility tree. */
export function SortableTh({ sortKey, label, sort, onSort, numeric = false }: Props) {
  const active = sort?.key === sortKey;
  const ariaSort = !active ? 'none' : sort.direction === 'asc' ? 'ascending' : 'descending';
  return (
    <th
      aria-sort={ariaSort}
      className={`report-th-sortable${numeric ? ' report-th-numeric' : ''}`}
      scope="col"
    >
      <button type="button" className="report-th-button" onClick={() => onSort(sortKey)}>
        <span>{label}</span>
        <span className="report-th-caret" aria-hidden="true">
          {!active ? '↕' : sort.direction === 'asc' ? '↑' : '↓'}
        </span>
      </button>
    </th>
  );
}
