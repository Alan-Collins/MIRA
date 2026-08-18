import { CountCell } from '../../components/manager/CountCell';
import { DebugJsonModal } from '../../components/manager/DebugJsonModal';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { StatusChip, TrendChip } from '../../components/manager/StatusChip';
import { displayObjectiveName, displayUserName, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import { filtersActive, type ReportFilters, type SortValue } from './tableTools';
import type {
  CompletionMasteryRow,
  HiddenTestResultRow,
  ObjectiveAnalytics,
  ObjectiveDebugPayload,
  ObjectiveDistributionRow,
  ObjectiveMisconceptionRow,
  ObjectiveStatusRow,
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

const misconceptionAccessor = (row: ObjectiveMisconceptionRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'events') return row.event_count;
  if (key === 'open') return row.open_count;
  if (key === 'resolved') return row.resolved_count;
  return row.student_count;
};

const completionAccessor = (row: CompletionMasteryRow, key: string): SortValue => {
  if (key === 'exercise') return row.exercise_title ?? `Exercise ${row.exercise_id}`;
  if (key === 'completed') return row.completed_count;
  if (key === 'mastered') return row.mastered_student_count;
  if (key === 'without_mastery') return row.completed_without_mastery_count;
  return row.popup_session_count ?? 0;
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
  unparented_misconceptions: null,
  exercise_completion_vs_mastery: [],
  hidden_test_results: [],
  regression_cases: [],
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
  onOpenRoster: (title: string, entries: RosterEntry[]) => void;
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
  const regressions = useReportTable(data.regression_cases, filters, statusAccessor);
  const completion = useReportTable(data.exercise_completion_vs_mastery, filters, completionAccessor);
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
        id="regressions"
        title="Regressions"
        count={regressions.count}
        totalCount={regressions.total}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={regressions.sort} onSort={regressions.onSort} />
              <SortableTh sortKey="student" label="Student" sort={regressions.sort} onSort={regressions.onSort} />
              <SortableTh sortKey="status" label="Status" sort={regressions.sort} onSort={regressions.onSort} />
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            {regressions.rows.map((item) => (
              <tr key={`${item.objective_id}-${item.user_id}`}>
                <td>{displayObjectiveName(item)}</td>
                <td>{displayUserName(item)}</td>
                <td>
                  <StatusChip status={item.current_status} />
                </td>
                <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
              </tr>
            ))}
            {regressions.rows.length === 0 && (
              <tr>
                <td colSpan={4}>No regressions detected.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="completion-vs-mastery"
        title="Completion vs Mastery"
        count={completion.count}
        hideWhenEmpty={hideEmpty}
      >
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="exercise" label="Exercise" sort={completion.sort} onSort={completion.onSort} />
              <SortableTh sortKey="completed" label="Completed" sort={completion.sort} onSort={completion.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={completion.sort} onSort={completion.onSort} numeric />
              <SortableTh
                sortKey="without_mastery"
                label="Completed Without Mastery"
                sort={completion.sort}
                onSort={completion.onSort}
                numeric
              />
              <SortableTh sortKey="popups" label="Popup uses" sort={completion.sort} onSort={completion.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {completion.rows.map((item) => {
              const name = item.exercise_title ?? `Exercise ${item.exercise_id}`;
              return (
                <tr key={item.exercise_id}>
                  <td>{name}</td>
                  <CountCell
                    value={item.completed_count}
                    roster={item.rosters?.completed}
                    title={`Completed — ${name}`}
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.mastered_student_count}
                    roster={item.rosters?.mastered}
                    title={`Mastered — ${name}`}
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.completed_without_mastery_count}
                    roster={item.rosters?.without_mastery}
                    title={`Completed without mastery — ${name}`}
                    onOpen={onOpenRoster}
                  />
                  <td className="report-cell-numeric">{item.popup_session_count ?? 0}</td>
                </tr>
              );
            })}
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
