/**
 * Who to talk to.
 *
 * A student is flagged for a struggling objective, an open misconception, a
 * regression (mastery earned in one session and lost, with high confidence, in
 * a later one), or for going quiet for a week after starting. Partial progress
 * alone never flags anyone: mid-course that is almost everyone, and counting it
 * as "at risk" buried the students actually in trouble.
 *
 * Rows arrive in the agreed priority order — struggling, open misconceptions,
 * regressed, inactive, not finished — and every column still sorts. Students who
 * have never used MIRA are left out server-side: not every student in a class
 * uses it, so their empty rows describe the class rather than a problem.
 *
 * Help-seeking (popup and mentor-chat counts) sits here rather than in Assisted
 * mastery: on its own it asked a manager to react to one student's habits;
 * beside everything else, it is a line of evidence.
 */

import { useState } from 'react';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { StatusChip, TrendChip } from '../../components/manager/StatusChip';
import { displayObjectiveName, displayUserName, formatDate, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { NeedsAttention, NeedsAttentionRow } from './types';

const accessor = (row: NeedsAttentionRow, key: string): SortValue => {
  switch (key) {
    case 'student': return displayUserName(row);
    case 'struggling': return row.struggling_count;
    case 'misconceptions': return row.open_misconception_count;
    case 'regressed': return row.regression_count;
    case 'capped': return row.capped_count;
    case 'not_finished': return row.not_finished_count;
    case 'last_active': return row.last_active;
    case 'progress': return row.progress.total ? row.progress.mastered / row.progress.total : null;
    case 'popup': return row.popup_count;
    default: return row.standalone_count;
  }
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
  const th = (sortKey: string, label: string, numeric = true) => (
    <SortableTh sortKey={sortKey} label={label} sort={table.sort} onSort={table.onSort} numeric={numeric} />
  );

  return (
    <ReportSection id="needs-attention" title="Students" count={table.count} totalCount={table.total} defaultOpen>
      <p className="report-section-note">
        A student is flagged for a struggling objective, an open misconception, a regression, or a
        week without activity after starting. Being partway through an objective is not a flag.
        Ordered struggling first, then open misconceptions, regressions, inactivity and unfinished
        exercises.
      </p>
      <table className="reporting-table">
        <thead>
          <tr>
            {th('student', 'Student', false)}
            {th('struggling', 'Struggling')}
            {th('misconceptions', 'Open misconceptions')}
            {th('regressed', 'Regressed')}
            {th('capped', 'Needs solo demo')}
            {th('not_finished', 'Not finished')}
            {th('last_active', 'Last active', false)}
            {th('progress', 'Progress')}
            {th('popup', 'Popup help')}
            {th('standalone', 'Mentor chat')}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((item) => {
            const name = displayUserName(item);
            const open = expanded === item.user_id;
            const classes = [
              item.flagged ? 'needs-attention-row--flagged' : '',
              open ? 'reporting-row--selected' : '',
            ].filter(Boolean).join(' ');
            return (
              <tr key={item.user_id} className={classes || undefined}>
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
                          <StatusChip status={objective.progress.status} />
                          {objective.progress.total > 0 && (
                            <span className="text-muted">
                              {`${objective.progress.mastered} of ${objective.progress.total}`}
                            </span>
                          )}
                          {objective.open_misconception_count > 0 && (
                            <span className="status-chip status-chip--misconception">
                              {`${objective.open_misconception_count} open misconception${objective.open_misconception_count === 1 ? '' : 's'}`}
                            </span>
                          )}
                          <TrendChip trend={objective.trend} />
                          {renderEvidenceAnchor('Evidence', objective.evidence_link)}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
                <td className="report-cell-numeric" title="Objectives where the student is struggling">{item.struggling_count}</td>
                <td className="report-cell-numeric" title="Open misconceptions">{item.open_misconception_count}</td>
                <td className="report-cell-numeric" title="Objectives that regressed">{item.regression_count}</td>
                <td className="report-cell-numeric" title="Held at partial pending an unassisted demonstration">{item.capped_count}</td>
                <td className="report-cell-numeric" title="Exercises started and not finished">{item.not_finished_count}</td>
                <td title="Most recent activity">
                  {formatDate(item.last_active)}
                  {item.inactive && <span className="report-flag">Inactive</span>}
                </td>
                <td className="report-cell-numeric" title="Criteria mastered">
                  {item.progress.total > 0 ? `${item.progress.mastered} of ${item.progress.total}` : '—'}
                </td>
                <td className="report-cell-numeric" title="Mentor popups opened mid-exercise">{item.popup_count}</td>
                <td className="report-cell-numeric" title="Mentor chats">{item.standalone_count}</td>
              </tr>
            );
          })}
          {table.rows.length === 0 && (
            <tr>
              <td colSpan={10}>No students have used MIRA yet.</td>
            </tr>
          )}
        </tbody>
      </table>
    </ReportSection>
  );
}
