import {
  MASTERY_STATUSES,
  humanizeStatus,
  type ReportFilters,
  type StudentFilter,
} from '../../views/reporting/tableTools';
import { displayUserName } from '../../views/reporting/shared';
import type { UserRecord } from '../../views/reporting/types';

/** Resolve a `<select>` value back to the student it names.
 *
 * The option value is the numeric `users.id` — stable, and unique in a way a
 * display name is not — but the filter has to travel with the username too,
 * because half the reporting payloads identify a row's student by that. */
function studentFor(students: UserRecord[], value: string): StudentFilter | null {
  const user = students.find((candidate) => String(candidate.id) === value);
  return user ? { userId: String(user.id), username: user.username } : null;
}

type Props = {
  users: UserRecord[];
  filters: ReportFilters;
  onChange: (filters: ReportFilters) => void;
  /** Hidden for sections whose rows are cohort aggregates. */
  showStudentAndStatus: boolean;
  hideEmpty: boolean;
  onHideEmptyChange: (value: boolean) => void;
};

/** Page-level reporting controls, sitting beside the module filter.
 *
 * These narrow every table in the active section at once, which is what makes
 * "how is this one student doing" a single action rather than a scan down eight
 * tables. Student and status are hidden where no row carries them, so the bar
 * never offers a control that cannot change what is on screen. */
export function ReportFilterBar({
  users,
  filters,
  onChange,
  showStudentAndStatus,
  hideEmpty,
  onHideEmptyChange,
}: Props) {
  const students = users.filter((user) => user.role !== 'manager');
  return (
    <div className="reporting-toolbar">
      {showStudentAndStatus && (
        <>
          <label htmlFor="reporting-student-filter">Student</label>
          <select
            id="reporting-student-filter"
            value={filters.student?.userId ?? 'all'}
            onChange={(e) => onChange({ ...filters, student: studentFor(students, e.target.value) })}
          >
            <option value="all">All students</option>
            {students.map((user) => (
              <option key={user.id} value={String(user.id)}>
                {displayUserName(user)}
              </option>
            ))}
          </select>

          <label htmlFor="reporting-status-filter">Status</label>
          <select
            id="reporting-status-filter"
            value={filters.status}
            onChange={(e) => onChange({ ...filters, status: e.target.value })}
          >
            <option value="all">All statuses</option>
            {MASTERY_STATUSES.map((status) => (
              <option key={status} value={status}>
                {humanizeStatus(status)}
              </option>
            ))}
          </select>
        </>
      )}
      <label className="reporting-checkbox">
        <input
          type="checkbox"
          checked={hideEmpty}
          onChange={(e) => onHideEmptyChange(e.target.checked)}
        />
        Hide empty tables
      </label>
    </div>
  );
}
