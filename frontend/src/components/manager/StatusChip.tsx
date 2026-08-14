import { humanizeStatus } from '../../views/reporting/tableTools';

/** A mastery status rendered as a colour-coded chip.
 *
 * Status is the column a manager scans down, and six underscore-separated words
 * in body text all look alike at a glance. The colour carries the severity so a
 * long table can be triaged without reading it. */
export function StatusChip({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-muted">—</span>;
  return (
    <span className={`status-chip status-chip--${status}`}>{humanizeStatus(status)}</span>
  );
}

/** The same treatment for a trend, whose only interesting value is a regression. */
export function TrendChip({ trend }: { trend: string | null | undefined }) {
  if (!trend) return <span className="text-muted">—</span>;
  return <span className={`trend-chip trend-chip--${trend}`}>{humanizeStatus(trend)}</span>;
}
