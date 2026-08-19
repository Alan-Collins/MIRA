/**
 * How much of each objective's mastery evidence was gathered under guidance.
 *
 * MIRA caps an assisted `mastered` demonstration at `partial` with
 * `pending_unassisted` set, so a student who only ever showed the concept with
 * the mentor's help is not finished with it. That cap is a correctness
 * mechanism explained to the *student*; a manager cannot act on it one person
 * at a time, and should not — steering a student toward specific work is the
 * mentor persona's job.
 *
 * What a manager can act on is the cohort figure. A high assisted share says
 * the material is too hard unaided: revise the exercise or its prerequisite.
 * The per-student rows this panel used to carry — who is capped, and who leans
 * on help — moved to the Needs attention view, where they sit beside everything
 * else that would make a manager worry about a particular person.
 */

import { CountCell } from '../../components/manager/CountCell';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { displayObjectiveName, formatPercent } from './shared';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { AssistedMastery, AssistedObjectiveRow, RosterEntry } from './types';

const objectiveAccessor = (row: AssistedObjectiveRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'mastery') return row.mastery_event_count;
  if (key === 'assisted') return row.assisted_event_count;
  if (key === 'share') return row.assisted_share;
  return row.capped_student_count;
};

const EMPTY: AssistedMastery = { capped: [], by_objective: [], by_student: [] };

type Props = {
  assisted: AssistedMastery | undefined;
  filters: ReportFilters;
  hideEmpty: boolean;
  onOpenRoster: (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;
};

export function AssistedMasteryPanel({ assisted, filters, hideEmpty, onOpenRoster }: Props) {
  const data = assisted ?? EMPTY;
  const objectives = useReportTable(data.by_objective, filters, objectiveAccessor);

  return (
    <>
      <ReportSection
        id="assisted-by-objective"
        title="Assisted share by objective"
        count={objectives.count}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          How much of each objective's mastery evidence was gathered while the student was
          being helped. A high share says something about the material, not the student.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={objectives.sort} onSort={objectives.onSort} />
              <SortableTh sortKey="mastery" label="Mastery events" sort={objectives.sort} onSort={objectives.onSort} numeric />
              <SortableTh sortKey="assisted" label="Assisted" sort={objectives.sort} onSort={objectives.onSort} numeric />
              <SortableTh sortKey="share" label="Share" sort={objectives.sort} onSort={objectives.onSort} numeric />
              <SortableTh sortKey="capped" label="Capped students" sort={objectives.sort} onSort={objectives.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {objectives.rows.map((item) => (
              <tr key={item.objective_id}>
                <td>{displayObjectiveName(item)}</td>
                <CountCell
                  value={item.mastery_event_count}
                  roster={item.rosters?.mastery_events}
                  title={`Mastery evidence — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <CountCell
                  value={item.assisted_event_count}
                  roster={item.rosters?.assisted_events}
                  title={`Assisted mastery evidence — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
                <td className="report-cell-numeric">{formatPercent(item.assisted_share)}</td>
                <CountCell
                  value={item.capped_student_count}
                  roster={item.rosters?.capped_students}
                  title={`Capped students — ${displayObjectiveName(item)}`}
                  onOpen={onOpenRoster}
                />
              </tr>
            ))}
            {objectives.rows.length === 0 && (
              <tr>
                <td colSpan={5}>No mastery evidence recorded yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

    </>
  );
}
