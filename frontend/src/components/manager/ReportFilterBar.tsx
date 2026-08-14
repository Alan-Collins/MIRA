import { MASTERY_STATUSES, humanizeStatus, type ReportFilters } from '../../views/reporting/tableTools';
import type { UserRecord } from '../../views/reporting/types';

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
            value={filters.userId}
            onChange={(e) => onChange({ ...filters, userId: e.target.value })}
          >
            <option value="all">All students</option>
            {students.map((user) => (
              <option key={user.id} value={String(user.id)}>
                {user.username}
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
