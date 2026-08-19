import { CountCell } from '../../components/manager/CountCell';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { displayObjectiveName } from './shared';
import { useReportTable } from './useReportTable';
import { NO_REPORT_FILTERS, type SortValue } from './tableTools';
import type {
  AuthoringInsights,
  CoverageGap,
  CriterionBottleneck,
  ExerciseCriterionScore,
  RosterEntry,
} from './types';

// Authoring insights are cohort aggregates: no row carries a student or a
// status, so the page-level filters cannot narrow them. They still sort.
const bottleneckAccessor = (row: CriterionBottleneck, key: string): SortValue => {
  if (key === 'criterion') return row.criterion_label;
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'students') return row.student_count;
  if (key === 'stalled') return row.stalled_count;
  if (key === 'mastered') return row.mastered_count;
  return row.stall_rate;
};

const gapAccessor = (row: CoverageGap, key: string): SortValue => {
  if (key === 'criterion') return row.criterion_label;
  if (key === 'objective') return displayObjectiveName(row);
  return row.reason;
};

const criterionAccessor = (
  row: ExerciseCriterionScore['criteria'][number],
  key: string,
): SortValue => (key === 'criterion' ? row.criterion_label : row.counts[key as keyof typeof row.counts]);

const COUNT_COLUMNS: { key: string; label: string }[] = [
  { key: 'mastered', label: 'Mastered' },
  { key: 'partial', label: 'Partial' },
  { key: 'struggling', label: 'Struggling' },
  { key: 'misconception', label: 'Misconception' },
  { key: 'insufficient_evidence', label: 'Insufficient' },
  { key: 'not_observed', label: 'Not observed' },
];

/** One exercise's criterion scoring — its own component so each instance owns
 *  its sort state, which a loop inside the parent could not give it. */
function ExerciseCriteriaTable({ exercise, hideEmpty }: { exercise: ExerciseCriterionScore; hideEmpty: boolean }) {
  const table = useReportTable(exercise.criteria, NO_REPORT_FILTERS, criterionAccessor);
  const title = `${exercise.exercise_title ?? `Exercise ${exercise.exercise_id}`} · ${exercise.attempted_count} attempted`;
  return (
    <ReportSection id={`exercise-${exercise.exercise_id}`} title={title} count={table.count} hideWhenEmpty={hideEmpty}>
      <table className="reporting-table">
        <thead>
          <tr>
            <SortableTh sortKey="criterion" label="Criterion" sort={table.sort} onSort={table.onSort} />
            {COUNT_COLUMNS.map((col) => (
              <SortableTh
                key={col.key}
                sortKey={col.key}
                label={col.label}
                sort={table.sort}
                onSort={table.onSort}
                numeric
              />
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((c) => (
            <tr key={c.criterion_id}>
              <td>{c.criterion_label}</td>
              {COUNT_COLUMNS.map((col) => (
                <td key={col.key} className="report-cell-numeric">
                  {c.counts[col.key as keyof typeof c.counts]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </ReportSection>
  );
}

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

  return (
    <>
      <ReportSection
        id="criterion-bottlenecks"
        title="Criterion Bottlenecks"
        count={bottlenecks.count}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="criterion" label="Criterion" sort={bottlenecks.sort} onSort={bottlenecks.onSort} />
              <SortableTh sortKey="objective" label="Objective" sort={bottlenecks.sort} onSort={bottlenecks.onSort} />
              <SortableTh sortKey="students" label="Students" sort={bottlenecks.sort} onSort={bottlenecks.onSort} numeric />
              <SortableTh sortKey="stalled" label="Stalled" sort={bottlenecks.sort} onSort={bottlenecks.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={bottlenecks.sort} onSort={bottlenecks.onSort} numeric />
              <SortableTh sortKey="stall_rate" label="Stall rate" sort={bottlenecks.sort} onSort={bottlenecks.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {bottlenecks.rows.map((item) => (
              <tr key={item.criterion_id}>
                <td>{item.criterion_label}</td>
                <td>{displayObjectiveName(item)}</td>
                <CountCell
                  value={item.student_count}
                  roster={item.rosters?.students}
                  title={`Students — ${item.criterion_label}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.stalled_count}
                  roster={item.rosters?.stalled}
                  title={`Stalled — ${item.criterion_label}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.mastered_count}
                  roster={item.rosters?.mastered}
                  title={`Mastered — ${item.criterion_label}`}
                  onOpen={onOpenRoster}
                />
                <td className="report-cell-numeric">{Math.round(item.stall_rate * 100)}%</td>
              </tr>
            ))}
            {bottlenecks.rows.length === 0 && (
              <tr>
                <td colSpan={6}>No criterion states yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="per-exercise-criteria"
        exportable={false}
        title="Per-Exercise Criterion Scoring"
        count={authoring.per_exercise_criteria.length}
        hideWhenEmpty={hideEmpty}
      >
        {authoring.per_exercise_criteria.length === 0 ? (
          <p>No exercises target mastery criteria yet.</p>
        ) : (
          authoring.per_exercise_criteria.map((ex) => (
            <ExerciseCriteriaTable key={ex.exercise_id} exercise={ex} hideEmpty={hideEmpty} />
          ))
        )}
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
