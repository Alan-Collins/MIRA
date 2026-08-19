import type { RosterEntry } from '../../views/reporting/types';

type Props = {
  value: number;
  /** The students this number counts. Absent or empty leaves it plain text. */
  roster?: RosterEntry[];
  /** What the set is — the roster dialog's heading, and the button's label. */
  title: string;
  onOpen: (title: string, entries: RosterEntry[]) => void;
  /** Hover text for the cell, where the column header alone is ambiguous. */
  cellTitle?: string;
};

/**
 * A count in an aggregate table, and the way into the students it counts.
 *
 * The affordance belongs on the cell rather than the row. A row-level
 * "Evidence" button on a table of tallies has to pick one student to stand for
 * all of them — which is exactly the bug this replaces — while a number is
 * already a precise claim about a named set. Clicking 7 under Mastered can only
 * mean those seven, so the dialog needs no disambiguating tabs.
 */
export function CountCell({ value, roster, title, onOpen, cellTitle }: Props) {
  if (!roster || roster.length === 0) {
    return <td className="report-cell-numeric" title={cellTitle}>{value}</td>;
  }
  const noun = roster.length === 1 ? 'student' : 'students';
  return (
    <td className="report-cell-numeric" title={cellTitle}>
      <button
        type="button"
        className="report-count-button"
        aria-label={`${roster.length} ${noun} — ${title}`}
        onClick={() => onOpen(title, roster)}
      >
        {value}
      </button>
    </td>
  );
}
