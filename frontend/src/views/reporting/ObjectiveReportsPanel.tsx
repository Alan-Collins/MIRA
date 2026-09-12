/**
 * Where the class stands on each learning goal, and what to reteach.
 *
 * The stored objective status folds two facts into one word: an open
 * misconception replaces the criterion roll-up. These tables keep them apart —
 * **criterion progress** ("2 of 2 mastered") beside an **open misconception**
 * count — so a student who demonstrated an idea and revealed a wrong belief
 * reads as both. Regressions are only mastery earned in one session and lost,
 * with high confidence, in a later one.
 */

import { Fragment } from 'react';
import { CountCell } from '../../components/manager/CountCell';
import { DebugJsonModal } from '../../components/manager/DebugJsonModal';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { StatusChip, TrendChip } from '../../components/manager/StatusChip';
import { displayObjectiveName, displayUserName, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import { filtersActive, type ReportFilters, type SortValue } from './tableTools';
import type {
  MisconceptionStatement,
  ObjectiveAnalytics,
  ObjectiveDebugPayload,
  ObjectiveDistributionRow,
  ObjectiveStatusRow,
  RegressionRow,
  RosterEntry,
} from './types';

// Sort accessors live at module scope: `useReportTable` memoises on them, so a
// fresh closure per render would re-sort every table on every keystroke.
const statusAccessor = (row: ObjectiveStatusRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'student') return displayUserName(row);
  if (key === 'progress') return row.progress.total ? row.progress.mastered / row.progress.total : null;
  if (key === 'misconceptions') return row.open_misconception_count;
  return row.trend;
};

const distributionAccessor = (row: ObjectiveDistributionRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'students') return row.student_count;
  if (key === 'mastered') return row.mastered_count;
  if (key === 'partial') return row.partial_count;
  if (key === 'struggling') return row.struggling_count;
  if (key === 'not_observed') return row.not_observed_count;
  return row.misconception_count;
};

const statementAccessor = (row: MisconceptionStatement, key: string): SortValue => {
  if (key === 'belief') return row.interpretation;
  if (key === 'students') return row.student_count;
  return row.open_count;
};

const regressionAccessor = (row: RegressionRow, key: string): SortValue =>
  key === 'objective' ? displayObjectiveName(row) : row.regressed_count;

const EMPTY: ObjectiveAnalytics = {
  status_by_student: [],
  mastery_distribution: [],
  misconception_frequency: [],
  misconception_statements: [],
  unparented_misconceptions: null,
  regressions: [],
};

const DISTRIBUTION_COLUMNS: { key: keyof ObjectiveDistributionRow & string; roster: string; label: string }[] = [
  { key: 'mastered_count', roster: 'mastered', label: 'Mastered' },
  { key: 'partial_count', roster: 'partial', label: 'Partial' },
  { key: 'struggling_count', roster: 'struggling', label: 'Struggling' },
  { key: 'not_observed_count', roster: 'not_observed', label: 'Not observed' },
];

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
  // The unattributed bucket has no student or status of its own, so a page filter
  // cannot narrow it — showing an unchanged pair of counts next to filtered rows
  // would read as "these belong to the student you selected". Hidden instead.
  const unparented = filtersActive(filters) ? null : data.unparented_misconceptions ?? null;
  const statements = useReportTable(data.misconception_statements, filters, statementAccessor);
  const regressions = useReportTable(data.regressions, filters, regressionAccessor);

  // Beliefs grouped under their objective, each group headed by the tally the
  // Misconception Frequency table used to show on its own. Groups follow that
  // tally's ranking; the column sort orders beliefs within a group.
  const tallies = new Map(data.misconception_frequency.map((row) => [row.objective_id, row]));
  const groupOrder: (number | null)[] = [
    ...data.misconception_frequency.map((row) => row.objective_id),
    ...statements.rows.map((row) => row.objective_id).filter((id) => id !== null && !tallies.has(id)),
    null,
  ];
  const groups = [...new Set(groupOrder)]
    .map((objectiveId) => ({
      objectiveId,
      beliefs: statements.rows.filter((row) => row.objective_id === objectiveId),
    }))
    .filter((group) => group.beliefs.length > 0);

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
        <p className="report-section-note">
          <strong>Progress</strong> is how many of the objective's criteria the student has mastered.
          An open misconception is counted beside it rather than replacing it.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={status.sort} onSort={status.onSort} />
              <SortableTh sortKey="student" label="Student" sort={status.sort} onSort={status.onSort} />
              <SortableTh sortKey="progress" label="Progress" sort={status.sort} onSort={status.onSort} />
              <SortableTh sortKey="misconceptions" label="Open misconceptions" sort={status.sort} onSort={status.onSort} />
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
                  <span className="report-progress">
                    <StatusChip status={item.progress.status} />
                    {item.progress.total > 0 && (
                      <span className="text-muted">{`${item.progress.mastered} of ${item.progress.total}`}</span>
                    )}
                  </span>
                </td>
                <td>
                  {item.open_misconception_count > 0 ? (
                    <span className="status-chip status-chip--misconception">
                      {`${item.open_misconception_count} open`}
                    </span>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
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
                <td colSpan={7}>No objective states match the current filters.</td>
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
        <p className="report-section-note">
          Of the students with evidence on each objective: mastered, partial, struggling and not
          observed add up to Students. <strong>Open misconception</strong> overlaps them.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={distribution.sort} onSort={distribution.onSort} />
              <SortableTh sortKey="students" label="Students" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh sortKey="partial" label="Partial" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh sortKey="struggling" label="Struggling" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh sortKey="not_observed" label="Not observed" sort={distribution.sort} onSort={distribution.onSort} numeric />
              <SortableTh sortKey="misconceptions" label="Open misconception" sort={distribution.sort} onSort={distribution.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {distribution.rows.map((item) => {
              const name = displayObjectiveName(item);
              return (
                <tr key={item.objective_id}>
                  <td>{name}</td>
                  <CountCell value={item.student_count} roster={item.rosters?.students} title={`Students — ${name}`} onOpen={onOpenRoster} />
                  {DISTRIBUTION_COLUMNS.map((col) => (
                    <CountCell
                      key={col.key}
                      value={item[col.key] as number}
                      roster={item.rosters?.[col.roster]}
                      title={`${col.label} — ${name}`}
                      onOpen={onOpenRoster}
                    />
                  ))}
                  <CountCell
                    value={item.misconception_count}
                    roster={item.rosters?.misconception}
                    title={`Open misconception — ${name}`}
                    onOpen={onOpenRoster}
                  />
                </tr>
              );
            })}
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
          The misconceptions themselves, as the extractor worded them, grouped by objective with each
          objective's totals on its heading row. A belief the class got wrong and then fixed stays
          here with nothing open against it, because what they used to think is worth knowing too.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="belief" label="Belief" sort={statements.sort} onSort={statements.onSort} />
              <SortableTh sortKey="students" label="Students" sort={statements.sort} onSort={statements.onSort} numeric />
              <SortableTh sortKey="open" label="Still open" sort={statements.sort} onSort={statements.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {groups.map(({ objectiveId, beliefs }) => {
              const tally = objectiveId === null ? unparented : tallies.get(objectiveId) ?? null;
              const label =
                objectiveId === null
                  ? 'Not linked to an objective'
                  : displayObjectiveName(tallies.get(objectiveId) ?? beliefs[0]);
              return (
                <Fragment key={objectiveId ?? 'unlinked'}>
                  <tr className="report-row-group">
                    <th scope="row">{label}</th>
                    {tally ? (
                      <>
                        <CountCell value={tally.student_count} roster={tally.rosters?.students} title={`Students — ${label}`} onOpen={onOpenRoster} />
                        <CountCell value={tally.open_count} roster={tally.rosters?.open} title={`Open misconceptions — ${label}`} onOpen={onOpenRoster} />
                      </>
                    ) : (
                      <td colSpan={2} />
                    )}
                  </tr>
                  {beliefs.map((item) => (
                    <tr key={`${item.objective_id ?? 'none'}-${item.interpretation}`}>
                      <td className="report-cell-belief">{item.interpretation}</td>
                      <CountCell
                        value={item.student_count}
                        roster={item.rosters?.students}
                        title={`Students who believe: ${item.interpretation}`}
                        onOpen={onOpenRoster}
                      />
                      <td className="report-cell-numeric">{item.open_count}</td>
                    </tr>
                  ))}
                </Fragment>
              );
            })}
            {statements.rows.length === 0 && (
              <tr>
                <td colSpan={3}>No misconceptions recorded.</td>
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
          A regression is mastery earned in one session and contradicted, with high confidence, in a
          later one — and still standing. A misconception surfaced alongside mastery in the same
          session is not one. Ranked by objective: a cluster on one objective says the exercise
          teaches something that does not stick. The roster pairs each student's sessions, earned
          then lost, so paging right runs the comparison.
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
    </>
  );
}
