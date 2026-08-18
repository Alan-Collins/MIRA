/**
 * Mastery a student only reached with a mentor's help.
 *
 * MIRA has always computed this — the extractor marks an item `guided`, and
 * `LearningStateService` caps such a `mastered` demonstration at `partial` with
 * `pending_unassisted` set — and has never shown it to anyone. The cap changes
 * what a student's record says; this is where a manager finds out why.
 *
 * Capped students lead, because that table is the only one here anybody can act
 * on: each row is one person who has shown the concept once, with help, and
 * needs one clean run to finish it.
 */

import { CountCell } from '../../components/manager/CountCell';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { StatusChip } from '../../components/manager/StatusChip';
import { displayObjectiveName, displayUserName, formatPercent, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type {
  AssistedMastery,
  AssistedObjectiveRow,
  AssistedStudentRow,
  CappedMasteryRow,
  RosterEntry,
} from './types';

const HELP_LABEL: Record<string, string> = {
  mentor_popup: 'Popup, mid-exercise',
  mentor_standalone: 'Mentor chat',
};

/** A popup during the work and a separate chat about it are different events. */
function helpLabel(context: string | null): string {
  if (!context) return '—';
  return HELP_LABEL[context] ?? context.replaceAll('_', ' ');
}

const cappedAccessor = (row: CappedMasteryRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'student') return displayUserName(row);
  if (key === 'help') return helpLabel(row.assistance_context);
  return row.updated_at;
};

const objectiveAccessor = (row: AssistedObjectiveRow, key: string): SortValue => {
  if (key === 'objective') return displayObjectiveName(row);
  if (key === 'mastery') return row.mastery_event_count;
  if (key === 'assisted') return row.assisted_event_count;
  if (key === 'share') return row.assisted_share;
  return row.capped_student_count;
};

const studentAccessor = (row: AssistedStudentRow, key: string): SortValue => {
  if (key === 'student') return displayUserName(row);
  if (key === 'capped') return row.capped_objective_count;
  if (key === 'mastered') return row.mastered_objective_count;
  if (key === 'popup') return row.popup_count;
  return row.standalone_count;
};

const EMPTY: AssistedMastery = { capped: [], by_objective: [], by_student: [] };

type Props = {
  assisted: AssistedMastery | undefined;
  filters: ReportFilters;
  hideEmpty: boolean;
  onOpenRoster: (title: string, entries: RosterEntry[]) => void;
};

export function AssistedMasteryPanel({ assisted, filters, hideEmpty, onOpenRoster }: Props) {
  const data = assisted ?? EMPTY;
  const capped = useReportTable(data.capped, filters, cappedAccessor);
  const objectives = useReportTable(data.by_objective, filters, objectiveAccessor);
  const students = useReportTable(data.by_student, filters, studentAccessor);

  return (
    <>
      <ReportSection
        id="capped-mastery"
        title="Awaiting an unassisted demonstration"
        count={capped.count}
        totalCount={capped.total}
        hideWhenEmpty={hideEmpty}
        defaultOpen
      >
        <p className="report-section-note">
          Each of these students has demonstrated the objective once, with help, and is held
          at <em>partial</em> until they show it on their own.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="objective" label="Objective" sort={capped.sort} onSort={capped.onSort} />
              <SortableTh sortKey="student" label="Student" sort={capped.sort} onSort={capped.onSort} />
              <SortableTh sortKey="help" label="Help received" sort={capped.sort} onSort={capped.onSort} />
              <th>Status</th>
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            {capped.rows.map((item) => (
              <tr key={`${item.objective_id}-${item.user_id}`}>
                <td>{displayObjectiveName(item)}</td>
                <td>{displayUserName(item)}</td>
                <td>{helpLabel(item.assistance_context)}</td>
                <td>
                  <StatusChip status={item.current_status} />
                </td>
                <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
              </tr>
            ))}
            {capped.rows.length === 0 && (
              <tr>
                <td colSpan={5}>
                  Nobody is currently capped. Every mastery on record was demonstrated
                  unassisted.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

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

      <ReportSection
        id="assisted-by-student"
        title="Help-seeking by student"
        count={students.count}
        totalCount={students.total}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          Students appear here with zeroes rather than vanishing: “needed no help” and “was
          never assessed” must not look the same.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="student" label="Student" sort={students.sort} onSort={students.onSort} />
              <SortableTh sortKey="capped" label="Capped" sort={students.sort} onSort={students.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={students.sort} onSort={students.onSort} numeric />
              <SortableTh sortKey="popup" label="Popup help" sort={students.sort} onSort={students.onSort} numeric />
              <SortableTh sortKey="standalone" label="Mentor chat" sort={students.sort} onSort={students.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {students.rows.map((item) => (
              <tr key={item.user_id}>
                <td>{displayUserName(item)}</td>
                <td className="report-cell-numeric">{item.capped_objective_count}</td>
                <td className="report-cell-numeric">{item.mastered_objective_count}</td>
                <td className="report-cell-numeric">{item.popup_count}</td>
                <td className="report-cell-numeric">{item.standalone_count}</td>
              </tr>
            ))}
            {students.rows.length === 0 && (
              <tr>
                <td colSpan={5}>No students assessed yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>
    </>
  );
}
