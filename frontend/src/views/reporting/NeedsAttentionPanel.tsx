/**
 * The one per-student view worth having.
 *
 * A manager does not act objective-by-objective on individual students —
 * steering someone toward specific work is the mentor persona's job, and no
 * report should ask a manager to do it. The exception is a student in trouble
 * *broadly*, and that fact used to be spread across objective statuses,
 * misconceptions, the assistance cap and abandoned sessions, in four different
 * sections. This is those signals on one row, worst first.
 *
 * Help-seeking (popup and mentor-chat counts) lives here rather than in
 * Assisted mastery for the same reason: on its own it asked a manager to react
 * to one student's habits; beside everything else, it is a line of evidence.
 */

import { useState } from 'react';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { StatusChip, TrendChip } from '../../components/manager/StatusChip';
import { displayObjectiveName, displayUserName, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { NeedsAttention, NeedsAttentionRow } from './types';

const accessor = (row: NeedsAttentionRow, key: string): SortValue => {
  if (key === 'student') return displayUserName(row);
  if (key === 'at_risk') return row.at_risk_count;
  if (key === 'misconceptions') return row.open_misconception_count;
  if (key === 'regressed') return row.regression_count;
  if (key === 'capped') return row.capped_count;
  if (key === 'unfinished') return row.abandoned_count;
  if (key === 'popup') return row.popup_count;
  if (key === 'standalone') return row.standalone_count;
  return row.mastered_count;
};

const EMPTY: NeedsAttention = { students: [] };

type Props = {
  needsAttention: NeedsAttention | undefined;
  filters: ReportFilters;
};

// Evidence anchors carry a `mira://` href and are opened by the page-level
// click delegate in `ReportingView`, as everywhere else in Reporting.
export function NeedsAttentionPanel({ needsAttention, filters }: Props) {
  const table = useReportTable((needsAttention ?? EMPTY).students, filters, accessor);
  const [expanded, setExpanded] = useState<string | null>(null);

  return (
    <ReportSection
      id="needs-attention"
      title="Students"
      count={table.count}
      totalCount={table.total}
      defaultOpen
    >
      <p className="report-section-note">
        Ranked by how much is going wrong at once. One at-risk objective is
        ordinary; a row that is high in every column is a student to talk to.
      </p>
      <table className="reporting-table">
        <thead>
          <tr>
            <SortableTh sortKey="student" label="Student" sort={table.sort} onSort={table.onSort} />
            <SortableTh sortKey="at_risk" label="At risk" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="misconceptions" label="Open misconceptions" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="regressed" label="Regressed" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="capped" label="Capped" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="unfinished" label="Unfinished" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="popup" label="Popup help" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="standalone" label="Mentor chat" sort={table.sort} onSort={table.onSort} numeric />
            <SortableTh sortKey="mastered" label="Mastered" sort={table.sort} onSort={table.onSort} numeric />
          </tr>
        </thead>
        <tbody>
          {table.rows.map((item) => {
            const name = displayUserName(item);
            const open = expanded === item.user_id;
            return (
              <tr key={item.user_id} className={open ? 'reporting-row--selected' : undefined}>
                <td>
                  {item.objectives.length > 0 ? (
                    <button
                      type="button"
                      className="report-expand-button"
                      aria-expanded={open}
                      onClick={() => setExpanded(open ? null : item.user_id)}
                    >
                      <span aria-hidden="true">{open ? '▾' : '▸'}</span> {name}
                    </button>
                  ) : (
                    <span>{name}</span>
                  )}
                  {item.never_assessed && <span className="report-flag">Never assessed</span>}
                  {open && (
                    <ul className="needs-attention-objectives">
                      {item.objectives.map((objective) => (
                        <li key={objective.objective_id}>
                          <span>{displayObjectiveName(objective)}</span>
                          <StatusChip status={objective.current_status} />
                          <TrendChip trend={objective.trend} />
                          {renderEvidenceAnchor('Evidence', objective.evidence_link)}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
                <td className="report-cell-numeric" title="Objectives at risk">{item.at_risk_count}</td>
                <td className="report-cell-numeric" title="Open misconceptions">{item.open_misconception_count}</td>
                <td className="report-cell-numeric" title="Objectives that regressed">{item.regression_count}</td>
                <td className="report-cell-numeric" title="Held at partial pending an unassisted demonstration">{item.capped_count}</td>
                <td className="report-cell-numeric" title="Unfinished sessions">{item.abandoned_count}</td>
                <td className="report-cell-numeric" title="Mentor popups opened mid-exercise">{item.popup_count}</td>
                <td className="report-cell-numeric" title="Mentor chats">{item.standalone_count}</td>
                <td className="report-cell-numeric" title="Objectives mastered">{item.mastered_count}</td>
              </tr>
            );
          })}
          {table.rows.length === 0 && (
            <tr>
              <td colSpan={9}>Nobody is flagged for attention.</td>
            </tr>
          )}
        </tbody>
      </table>
    </ReportSection>
  );
}
