/**
 * Authoring insights: which criteria the exercises fail to draw out, and which
 * no exercise reaches at all.
 *
 * Criterion Bottlenecks is the per-exercise outcome keyed by criterion — across
 * the exercises targeting a criterion, each assessed student's best status on
 * it. Ranked by the share showing none, because that is the fault an author can
 * fix. It used to rank stalled *states*, which counted every partial student as
 * stuck and could never see a misconception. The per-exercise criterion scoring
 * that lived here is the drill-down on the per-exercise table now.
 */

import { Fragment } from 'react';
import { CountCell } from '../../components/manager/CountCell';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { displayObjectiveName, formatPercent } from './shared';
import { useReportTable } from './useReportTable';
import { NO_REPORT_FILTERS, type SortValue } from './tableTools';
import type { AuthoringInsights, CoverageGap, CriterionBottleneck, RosterEntry } from './types';

// Authoring insights are cohort aggregates: no row carries a student or a
// status, so the page-level filters cannot narrow them. They still sort.
const bottleneckAccessor = (row: CriterionBottleneck, key: string): SortValue => {
  switch (key) {
    case 'criterion': return row.criterion_label;
    case 'objective': return displayObjectiveName(row);
    case 'exercises': return row.exercise_count;
    case 'students': return row.student_count;
    case 'mastered': return row.mastered_count;
    case 'partial': return row.partial_count;
    case 'none': return row.none_count;
    case 'misconception': return row.misconception_count;
    default: return row.none_rate;
  }
};

const gapAccessor = (row: CoverageGap, key: string): SortValue => {
  if (key === 'criterion') return row.criterion_label;
  if (key === 'objective') return displayObjectiveName(row);
  return row.reason;
};

const BOTTLENECK_COUNTS: { key: 'mastered' | 'partial' | 'none' | 'misconception'; label: string }[] = [
  { key: 'mastered', label: 'Mastered' },
  { key: 'partial', label: 'Partial' },
  { key: 'none', label: 'None' },
  { key: 'misconception', label: 'Misconception surfaced' },
];

export function AuthoringInsightsPanel({
  authoring,
  hideEmpty,
  onOpenRoster,
}: {
  authoring: AuthoringInsights;
  hideEmpty: boolean;
  onOpenRoster: (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;
}) {
  const bottlenecks = useReportTable(authoring.criterion_bottlenecks, NO_REPORT_FILTERS, bottleneckAccessor);
  const gaps = useReportTable(authoring.coverage_gaps, NO_REPORT_FILTERS, gapAccessor);
  const th = (sortKey: string, label: string, numeric = true) => (
    <SortableTh sortKey={sortKey} label={label} sort={bottlenecks.sort} onSort={bottlenecks.onSort} numeric={numeric} />
  );

  return (
    <>
      <ReportSection
        id="criterion-bottlenecks"
        title="Criterion Bottlenecks"
        count={bottlenecks.count}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          For each criterion, across the exercises that target it: of the students assessed, how many
          mastered it, showed it partly, or showed none of it at all. Ranked by the share showing
          none — the criterion the exercises are not drawing out. Misconceptions overlap the other
          columns.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              {th('criterion', 'Criterion', false)}
              {th('objective', 'Objective', false)}
              {th('exercises', 'Exercises')}
              {th('students', 'Assessed')}
              {BOTTLENECK_COUNTS.map((col) => (
                <Fragment key={col.key}>{th(col.key, col.label)}</Fragment>
              ))}
              {th('none_rate', 'None rate')}
            </tr>
          </thead>
          <tbody>
            {bottlenecks.rows.map((item) => (
              <tr key={item.criterion_id}>
                <td>{item.criterion_label}</td>
                <td>{displayObjectiveName(item)}</td>
                <td className="report-cell-numeric">{item.exercise_count}</td>
                <CountCell
                  value={item.student_count}
                  roster={item.rosters?.students}
                  title={`Assessed — ${item.criterion_label}`}
                  onOpen={onOpenRoster}
                />
                {BOTTLENECK_COUNTS.map((col) => (
                  <CountCell
                    key={col.key}
                    value={item[`${col.key}_count`]}
                    roster={item.rosters?.[col.key]}
                    title={`${col.label} — ${item.criterion_label}`}
                    onOpen={onOpenRoster}
                  />
                ))}
                <td className="report-cell-numeric">{formatPercent(item.none_rate)}</td>
              </tr>
            ))}
            {bottlenecks.rows.length === 0 && (
              <tr>
                <td colSpan={9}>No assessed students on any targeted criterion yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection id="coverage-gaps" title="Coverage Gaps" count={gaps.count} hideWhenEmpty={hideEmpty}>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="criterion" label="Criterion" sort={gaps.sort} onSort={gaps.onSort} />
              <SortableTh sortKey="objective" label="Objective" sort={gaps.sort} onSort={gaps.onSort} />
              <SortableTh sortKey="reason" label="Gap" sort={gaps.sort} onSort={gaps.onSort} />
            </tr>
          </thead>
          <tbody>
            {gaps.rows.map((item) => (
              <tr key={item.criterion_id}>
                <td>{item.criterion_label}</td>
                <td>{displayObjectiveName(item)}</td>
                <td>{item.reason === 'untargeted' ? 'No exercise targets it' : 'Never observed'}</td>
              </tr>
            ))}
            {gaps.rows.length === 0 && (
              <tr>
                <td colSpan={3}>No coverage gaps — every criterion is targeted and observed.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>
    </>
  );
}
