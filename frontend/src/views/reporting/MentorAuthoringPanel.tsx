/**
 * What students keep asking the mentor to build practice for.
 *
 * The course's own coverage view answers "what does the course offer for this
 * objective?" and deliberately counts only manager-authored exercises. This
 * answers the inverse: where students, one at a time, went to the mentor for
 * extra practice. Neither number means much alone — the pair does.
 *
 * The row worth acting on is heavy mentor demand against thin course coverage:
 * a gap the cohort has been routing around individually, which nothing else in
 * Reporting surfaces. Sorted with that row first.
 *
 * `Students` is not a duplicate of `Exercises`: two exercises for one student is
 * one person's difficulty, two for two students is a cohort signal.
 */

import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { exerciseKindLabel } from '../../lib/exerciseKinds';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { MentorAuthoringRow, MentorUntargetedRow } from './types';

const accessor = (row: MentorAuthoringRow, key: string): SortValue => {
  if (key === 'objective') return row.objective_label ?? row.objective_slug;
  if (key === 'mentor') return row.mentor_exercise_count;
  if (key === 'students') return row.student_count;
  if (key === 'course') return row.course_exercise_count;
  return row.mentor_exercise_count;
};

function kindSummary(byKind: Record<string, number>): string {
  const entries = Object.entries(byKind);
  if (entries.length === 0) return '—';
  return entries
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([kind, count]) => `${exerciseKindLabel(kind)} ×${count}`)
    .join(', ');
}

type Props = {
  rows: MentorAuthoringRow[] | undefined;
  // Mentor practice targeting no objective, by module. Absent from a server
  // that predates untargeted exercises.
  untargeted?: MentorUntargetedRow[];
  filters: ReportFilters;
  hideEmpty: boolean;
};

export function MentorAuthoringPanel({ rows, untargeted, filters, hideEmpty }: Props) {
  const table = useReportTable(rows ?? [], filters, accessor);

  return (
    <ReportSection
      id="mentor-authoring"
      title="Mentor-authored demand"
      count={table.count}
      totalCount={table.total}
      hideWhenEmpty={hideEmpty}
      defaultOpen
    >
      <p className="text-muted">
        Objectives students went to the mentor for extra practice on, beside what the
        course itself offers for each. Heavy mentor demand against thin course coverage
        is a gap the cohort has been working around one student at a time.
      </p>
      <table className="reporting-table">
        <thead>
          <tr>
            <SortableTh
              sortKey="objective"
              label="Objective"
              sort={table.sort}
              onSort={table.onSort}
            />
            <SortableTh
              sortKey="mentor"
              label="Mentor exercises"
              sort={table.sort}
              onSort={table.onSort}
            />
            <SortableTh
              sortKey="students"
              label="Students"
              sort={table.sort}
              onSort={table.onSort}
            />
            <SortableTh
              sortKey="course"
              label="Course exercises"
              sort={table.sort}
              onSort={table.onSort}
            />
            <th>Kinds</th>
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row) => (
            <tr key={`${row.course_run_id}-${row.objective_slug}`} className="reporting-row">
              <td>{row.objective_label ?? row.objective_slug}</td>
              <td>{row.mentor_exercise_count}</td>
              <td>{row.student_count}</td>
              <td>
                {row.course_exercise_count}
                {row.mentor_exercise_count > 0 && row.course_exercise_count === 0 && (
                  <span className="badge badge--warning"> gap</span>
                )}
              </td>
              <td>{kindSummary(row.by_kind)}</td>
            </tr>
          ))}
          {table.rows.length === 0 && (
            <tr>
              <td colSpan={5}>No approved objectives yet.</td>
            </tr>
          )}
        </tbody>
      </table>
      {untargeted && untargeted.length > 0 && (
        <>
          <h3>Practice beyond the objectives</h3>
          <p className="text-muted">
            Exercises the mentor built that target no objective — what students asked for that
            the course has no objective to describe. Recurring titles in one module are a
            candidate for a new objective or a course exercise.
          </p>
          <table className="reporting-table" aria-label="Practice beyond the objectives">
            <thead>
              <tr>
                <th>Module</th>
                <th>Mentor exercises</th>
                <th>Students</th>
                <th>Kinds</th>
                <th>Titles</th>
              </tr>
            </thead>
            <tbody>
              {untargeted.map((row) => (
                <tr key={`${row.course_run_id}-${row.module_id ?? 'none'}`} className="reporting-row">
                  <td>{row.module_title ?? 'No module'}</td>
                  <td>{row.mentor_exercise_count}</td>
                  <td>{row.student_count}</td>
                  <td>{kindSummary(row.by_kind)}</td>
                  <td>{row.titles.join('; ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </ReportSection>
  );
}
