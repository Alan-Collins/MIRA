import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { displayObjectiveName } from './shared';
import { useReportTable } from './useReportTable';
import { NO_REPORT_FILTERS, type SortValue } from './tableTools';
import type { AnalyticsOverview, ObjectiveDistributionRow } from './types';

const accessor = (row: ObjectiveDistributionRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'students') return row.student_count;
  if (key === 'mastered') return row.mastered_count;
  return row.misconception_count;
};

export function OverviewPanel({
  overview,
  hideEmpty,
}: {
  overview: AnalyticsOverview;
  hideEmpty: boolean;
}) {
  const rows = overview.objectives?.mastery_distribution ?? [];
  // Per-objective totals, so the page-level student filter has nothing to say
  // about them — Objective reports is where a single student's rows live.
  const table = useReportTable(rows, NO_REPORT_FILTERS, accessor);

  return (
    <>
      <p className="reporting-totals">
        {overview.totals.student_count} students across {overview.totals.exercise_count} exercises and{' '}
        {overview.totals.session_count} analyzed sessions.
      </p>
      <ReportSection
        id="overview-mastery"
        title="Objective Mastery Summary"
        count={table.count}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={table.sort} onSort={table.onSort} />
              <SortableTh sortKey="students" label="Students" sort={table.sort} onSort={table.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={table.sort} onSort={table.onSort} numeric />
              <SortableTh
                sortKey="misconceptions"
                label="Misconceptions"
                sort={table.sort}
                onSort={table.onSort}
                numeric
              />
            </tr>
          </thead>
          <tbody>
            {table.rows.map((item) => (
              <tr key={item.objective_id}>
                <td>{displayObjectiveName(item)}</td>
                <td className="report-cell-numeric">{item.student_count}</td>
                <td className="report-cell-numeric">{item.mastered_count}</td>
                <td className="report-cell-numeric">{item.misconception_count}</td>
              </tr>
            ))}
            {table.rows.length === 0 && (
              <tr>
                <td colSpan={4}>No objective states derived yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>
    </>
  );
}
