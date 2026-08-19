import { CountCell } from '../../components/manager/CountCell';
import { DebugJsonModal } from '../../components/manager/DebugJsonModal';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { StatusChip, TrendChip } from '../../components/manager/StatusChip';
import { displayObjectiveName, displayUserName, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import { filtersActive, type ReportFilters, type SortValue } from './tableTools';
import type {
  HiddenTestResultRow,
  MisconceptionStatement,
  ObjectiveAnalytics,
  ObjectiveDebugPayload,
  ObjectiveDistributionRow,
  ObjectiveMisconceptionRow,
  ObjectiveStatusRow,
  RegressionRow,
  RosterEntry,
} from './types';

// Sort accessors live at module scope: `useReportTable` memoises on them, so a
// fresh closure per render would re-sort every table on every keystroke.
const statusAccessor = (row: ObjectiveStatusRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'student') return displayUserName(row);
  if (key === 'status') return row.current_status;
  return row.trend;
};

const distributionAccessor = (row: ObjectiveDistributionRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'students') return row.student_count;
  if (key === 'mastered') return row.mastered_count;
  return row.misconception_count;
};

const statementAccessor = (row: MisconceptionStatement, key: string): SortValue => {
  if (key === 'belief') return row.interpretation;
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'students') return row.student_count;
  if (key === 'open') return row.open_count;
  return row.last_seen;
};

const regressionAccessor = (row: RegressionRow, key: string): SortValue =>
  key === 'objective' ? displayObjectiveName(row) : row.regressed_count;

const misconceptionAccessor = (row: ObjectiveMisconceptionRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'events') return row.event_count;
  if (key === 'open') return row.open_count;
  if (key === 'resolved') return row.resolved_count;
  return row.student_count;
};


const hiddenTestAccessor = (row: HiddenTestResultRow, key: string): SortValue => {
  if (key === 'exercise') return row.exercise_title ?? `Exercise ${row.exercise_id}`;
  if (key === 'runs') return row.run_count;
  if (key === 'passed') return row.passed_count;
  return row.passed_without_mastery_count;
};

const EMPTY: ObjectiveAnalytics = {
  status_by_student: [],
  mastery_distribution: [],
  misconception_frequency: [],
  misconception_statements: [],
  unparented_misconceptions: null,
  hidden_test_results: [],
  regressions: [],
  students_needing_follow_up: [],
};

type Props = {
  objectives: ObjectiveAnalytics | undefined;
  filters: ReportFilters;
  hideEmpty: boolean;
  objectiveDebug: ObjectiveDebugPayload | null;
  /** The row the open debug dialog belongs to; `null` when none is open. */
  objectiveDebugKey: string | null;
  objectiveDebugLoading: boolean;
  objectiveDebugError: string | null;
  onDebug: (row: ObjectiveStatusRow) => void;
  onCloseDebug: () => void;
  /** Open the students behind a count. Aggregate rows have no single session to
   *  point at, so the drill-down hangs off the number rather than the row. */
  onOpenRoster: (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;
};

export function ObjectiveReportsPanel({
  objectives,
  filters,
  hideEmpty,
  objectiveDebug,
  objectiveDebugKey,
  objectiveDebugLoading,
  objectiveDebugError,
  onDebug,
  onCloseDebug,
  onOpenRoster,
}: Props) {
  const data = objectives ?? EMPTY;

  const status = useReportTable(data.status_by_student, filters, statusAccessor);
  const distribution = useReportTable(data.mastery_distribution, filters, distributionAccessor);
  const misconceptions = useReportTable(data.misconception_frequency, filters, misconceptionAccessor);
  // The unattributed bucket has no student or status of its own, so a page filter
  // cannot narrow it — showing an unchanged pair of counts next to filtered rows
  // would read as "these belong to the student you selected". Hidden instead.
  const unparented = filtersActive(filters) ? null : data.unparented_misconceptions ?? null;
  const statements = useReportTable(data.misconception_statements, filters, statementAccessor);
  const regressions = useReportTable(data.regressions, filters, regressionAccessor);
  const hiddenTests = useReportTable(data.hidden_test_results, filters, hiddenTestAccessor);

  return (
    <>
      {objectiveDebugKey && (
        <DebugJsonModal
          title="Objective Debug"
          subtitle={objectiveDebugKey}
          payload={objectiveDebug}
          loading={objectiveDebugLoading}
          error={objectiveDebugError}
          onClose={onCloseDebug}
        />
      )}
      <ReportSection
        id="status-by-student"
        title="Status by Student"
        count={status.count}
        totalCount={status.total}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={status.sort} onSort={status.onSort} />
              <SortableTh sortKey="student" label="Student" sort={status.sort} onSort={status.onSort} />
              <SortableTh sortKey="status" label="Status" sort={status.sort} onSort={status.onSort} />
              <SortableTh sortKey="trend" label="Trend" sort={status.sort} onSort={status.onSort} />
              <th>Evidence</th>
              <th>Debug</th>
            </tr>
          </thead>
          <tbody>
            {status.rows.map((item) => (
              <tr key={`${item.objective_id}-${item.user_id}`}>
                <td>{displayObjectiveName(item)}</td>
                <td>{displayUserName(item)}</td>
                <td>
                  <StatusChip status={item.current_status} />
                </td>
                <td>
                  <TrendChip trend={item.trend} />
                </td>
                <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                <td>
                  <button className="btn-secondary btn-small" onClick={() => onDebug(item)}>
                    Debug
                  </button>
                </td>
              </tr>
            ))}
            {status.rows.length === 0 && (
              <tr>
                <td colSpan={6}>No objective states match the current filters.</td>
              </tr>
            )}
          </tbody>
        </table>

      </ReportSection>

      <ReportSection
        id="mastery-distribution"
        title="Objective Mastery Distribution"
        count={distribution.count}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={distribution.sort} onSort={distribution.onSort} />
              <SortableTh sortKey="students" label="Students" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh
                sortKey="misconceptions"
                label="Students with a misconception"
                sort={distribution.sort}
                onSort={distribution.onSort}
                numeric
              />
            </tr>
          </thead>
          <tbody>
            {distribution.rows.map((item) => (
              <tr key={item.objective_id}>
                <td>{displayObjectiveName(item)}</td>
                <CountCell
                  value={item.student_count}
                  roster={item.rosters?.students}
                  title={`Students — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.mastered_count}
                  roster={item.rosters?.mastered}
                  title={`Mastered — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.misconception_count}
                  roster={item.rosters?.misconception}
                  title={`Misconception — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
              </tr>
            ))}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="misconception-frequency"
        title="Misconception Frequency"
        count={misconceptions.count + (unparented ? 1 : 0)}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={misconceptions.sort} onSort={misconceptions.onSort} />
              <SortableTh sortKey="events" label="Events" sort={misconceptions.sort} onSort={misconceptions.onSort} numeric />
              <SortableTh sortKey="open" label="Open" sort={misconceptions.sort} onSort={misconceptions.onSort} numeric />
              <SortableTh sortKey="resolved" label="Resolved" sort={misconceptions.sort} onSort={misconceptions.onSort} numeric />
              <SortableTh sortKey="students" label="Students" sort={misconceptions.sort} onSort={misconceptions.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {misconceptions.rows.map((item) => (
              <tr key={item.objective_id}>
                <td>{displayObjectiveName(item)}</td>
                <CountCell
                  value={item.event_count}
                  roster={item.rosters?.events}
                  title={`Misconception events — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.open_count}
                  roster={item.rosters?.open}
                  title={`Open misconceptions — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.resolved_count}
                  roster={item.rosters?.resolved}
                  title={`Resolved misconceptions — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.student_count}
                  roster={item.rosters?.students}
                  title={`Students — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
              </tr>
            ))}
            {unparented && (
              <tr>
                <td>Not linked to an objective</td>
                <CountCell
                  value={unparented.event_count}
                  roster={unparented.rosters?.events}
                  title="Misconception events — not linked to an objective"
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={unparented.open_count}
                  roster={unparented.rosters?.open}
                  title="Open misconceptions — not linked to an objective"
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={unparented.resolved_count}
                  roster={unparented.rosters?.resolved}
                  title="Resolved misconceptions — not linked to an objective"
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={unparented.student_count}
                  roster={unparented.rosters?.students}
                  title="Students — not linked to an objective"
                  onOpen={onOpenRoster}
                />
              </tr>
            )}
            {misconceptions.rows.length === 0 && !unparented && (
              <tr>
                <td colSpan={5}>No misconceptions recorded.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="misconception-statements"
        title="What students believe"
        count={statements.count}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          The misconceptions themselves, as the extractor worded them, most widely held first —
          the one thing on this page that can change a lecture rather than describe a cohort.
          A belief the class got wrong and then fixed stays here with nothing open against it,
          because what they used to think is worth knowing too.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="belief" label="Belief" sort={statements.sort} onSort={statements.onSort} />
              <SortableTh sortKey="objective" label="Objective" sort={statements.sort} onSort={statements.onSort} />
              <SortableTh sortKey="students" label="Students" sort={statements.sort} onSort={statements.onSort} numeric />
              <SortableTh sortKey="open" label="Still open" sort={statements.sort} onSort={statements.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {statements.rows.map((item) => (
              <tr key={`${item.objective_id ?? 'none'}-${item.interpretation}`}>
                <td className="report-cell-belief">{item.interpretation}</td>
                <td>{item.objective_label ?? 'Not linked to an objective'}</td>
                <CountCell
                  value={item.student_count}
                  roster={item.rosters?.students}
                  title={`Students who believe: ${item.interpretation}`}
                  onOpen={onOpenRoster}
                />
                <td className="report-cell-numeric">{item.open_count}</td>
              </tr>
            ))}
            {statements.rows.length === 0 && (
              <tr>
                <td colSpan={4}>No misconceptions recorded.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="regressions"
        title="Regressions"
        count={regressions.count}
        totalCount={regressions.total}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          Ranked by objective. One student losing a concept is between them and the mentor; a
          cluster on one objective says the exercise teaches something that does not stick — or
          that the extractor is contradicting itself between session kinds. The roster pairs each
          student's sessions, earned then lost, so paging right runs the comparison.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={regressions.sort} onSort={regressions.onSort} />
              <SortableTh sortKey="regressed" label="Students who regressed" sort={regressions.sort} onSort={regressions.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {regressions.rows.map((item) => (
              <tr key={item.objective_id}>
                <td>{displayObjectiveName(item)}</td>
                <CountCell
                  value={item.regressed_count}
                  roster={item.rosters?.sessions}
                  title={`Regressed — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                  unit="session"
                />
              </tr>
            ))}
            {regressions.rows.length === 0 && (
              <tr>
                <td colSpan={2}>No regressions detected.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="hidden-tests"
        title="Hidden Tests"
        count={hiddenTests.count}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="exercise" label="Exercise" sort={hiddenTests.sort} onSort={hiddenTests.onSort} />
              <SortableTh sortKey="runs" label="Runs" sort={hiddenTests.sort} onSort={hiddenTests.onSort} numeric />
              <SortableTh sortKey="passed" label="Passed" sort={hiddenTests.sort} onSort={hiddenTests.onSort} numeric />
              <SortableTh
                sortKey="passed_without_mastery"
                label="Passed Without Mastery"
                sort={hiddenTests.sort}
                onSort={hiddenTests.onSort}
                numeric
              />
            </tr>
          </thead>
          <tbody>
            {hiddenTests.rows.map((item) => {
              const name = item.exercise_title ?? `Exercise ${item.exercise_id}`;
              return (
                <tr key={item.exercise_id}>
                  <td>{name}</td>
                  <CountCell
                    value={item.run_count}
                    roster={item.rosters?.runs}
                    title={`Hidden test runs — ${name}`}
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.passed_count}
                    roster={item.rosters?.passed}
                    title={`Passed — ${name}`}
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.passed_without_mastery_count}
                    roster={item.rosters?.passed_without_mastery}
                    title={`Passed without mastery — ${name}`}
                    onOpen={onOpenRoster}
                  />
                </tr>
              );
            })}
          </tbody>
        </table>
      </ReportSection>

    </>
  );
}
