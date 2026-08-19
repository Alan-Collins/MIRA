import { useRef, useState, type ReactNode } from 'react';
import { countLabel } from '../../views/reporting/tableTools';
import { csvFilename, downloadCsv, tableToCsv } from '../../lib/tableCsv';

type Props = {
  id: string;
  title: string;
  /** Rows currently shown — after any page-level filter. */
  count: number;
  /** Rows before filtering. Omit when nothing can filter this table. */
  totalCount?: number;
  /** Drop the section from the page entirely when it has no rows. */
  hideWhenEmpty?: boolean;
  defaultOpen?: boolean;
  /** Offer the section's table as a CSV download. Off for sections whose body
   *  is not a table (charts, histograms, a stack of sub-tables). */
  exportable?: boolean;
  children: ReactNode;
};

/** One collapsible table on a reporting page.
 *
 * Closed by default: the objective report stacks eight tables, and opening the
 * page onto all of them at once is the thing that made it unreadable. The count
 * in the header is what replaces the open table — enough to decide whether this
 * is the one you want without expanding it. */
export function ReportSection({
  id,
  title,
  count,
  totalCount,
  hideWhenEmpty = false,
  defaultOpen = false,
  exportable = true,
  children,
}: Props) {
  const [open, setOpen] = useState(defaultOpen);
  const bodyRef = useRef<HTMLDivElement>(null);
  if (hideWhenEmpty && count === 0) return null;
  const bodyId = `report-section-body-${id}`;

  function exportCsv() {
    const table = bodyRef.current?.querySelector('table');
    if (!table) return;
    downloadCsv(csvFilename(title), tableToCsv(table as HTMLTableElement));
  }
  return (
    <section className="report-section">
      <h3 className="report-section-heading">
        <button
          type="button"
          className="report-section-toggle"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((prev) => !prev)}
        >
          <span className="report-section-caret" aria-hidden="true">
            {open ? '▾' : '▸'}
          </span>
          <span className="report-section-title">{title}</span>
          <span className="report-section-count">{countLabel(count, totalCount ?? count)}</span>
        </button>
        {open && exportable && count > 0 && (
          <button
            type="button"
            className="btn-secondary btn-small report-section-export"
            onClick={exportCsv}
          >
            Export CSV
          </button>
        )}
      </h3>
      {open && (
        <div className="report-section-body" id={bodyId} ref={bodyRef}>
          {children}
        </div>
      )}
    </section>
  );
}
