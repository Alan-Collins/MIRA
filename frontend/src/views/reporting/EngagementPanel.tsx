/**
 * One exercise, end to end.
 *
 * Eligibility, starting, the two kinds of "done", mastery, retries and
 * abandonment were four tables across two sections, all keyed by the same
 * exercise. They are one row now, because the exercise is the unit a manager
 * decides about: whether to re-scope it, rewrite its brief, or reteach what it
 * targets. The students behind each count are the evidence for that decision,
 * and hang off the numbers.
 *
 * The denominator is visibility-aware: "eligible" counts the students who can
 * *see* the exercise right now, through the same date gating the student routes
 * use. That makes the figure move as windows open and close, which is why the
 * panel states the moment it was evaluated at — a number that silently changes
 * underneath a reader is worse than one that says when it was true.
 */

import { CountCell } from '../../components/manager/CountCell';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { Engagement, FunnelRow, RosterEntry } from './types';

const exerciseName = (row: { exercise_title: string | null; exercise_id: number }) =>
  row.exercise_title ?? `Exercise ${row.exercise_id}`;

const funnelAccessor = (row: FunnelRow, key: string): SortValue => {
  if (key === 'exercise') return exerciseName(row);
  if (key === 'eligible') return row.eligible_count;
  if (key === 'started') return row.started_count;
  if (key === 'marked_done') return row.marked_done_count;
  if (key === 'completed') return row.completed_count;
  if (key === 'mastered') return row.mastered_student_count;
  if (key === 'without_mastery') return row.completed_without_mastery_count;
  if (key === 'retried') return row.retried_count;
  if (key === 'unfinished') return row.unfinished_count;
  if (key === 'never_started') return row.never_started_count;
  if (key === 'minutes') return row.median_minutes;
  return row.median_turns;
};



const EMPTY: Engagement = { at: '', funnel: [] };

function formatMinutes(value: number | null): string {
  if (value === null) return '—';
  if (value < 60) return `${Math.round(value)}m`;
  return `${Math.floor(value / 60)}h ${Math.round(value % 60)}m`;
}

type Props = {
  engagement: Engagement | undefined;
  filters: ReportFilters;
  hideEmpty: boolean;
  onOpenRoster: (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;
};

export function EngagementPanel({ engagement, filters, hideEmpty, onOpenRoster }: Props) {
  const data = engagement ?? EMPTY;
  const funnel = useReportTable(data.funnel, filters, funnelAccessor);

  return (
    <>
      <ReportSection
        id="exercise-funnel"
        title="Per exercise"
        count={funnel.count}
        hideWhenEmpty={hideEmpty}
        defaultOpen
      >
        <p className="report-section-note">
          One exercise end to end: who could see it, who started, who got through, and what
          they learned. Eligible counts the students who can see it
          {data.at ? ` as of ${new Date(data.at).toLocaleString()}` : ''} — an exercise whose
          window has closed has none, rather than the whole cohort. <strong>Marked done</strong>
          is the student's own flag; <strong>assessed complete</strong> is the extractor's
          verdict on the transcript. A wide gap between them is worth a look.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="exercise" label="Exercise" sort={funnel.sort} onSort={funnel.onSort} />
              <SortableTh sortKey="eligible" label="Eligible" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="started" label="Started" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="marked_done" label="Marked done" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="completed" label="Assessed complete" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="mastered" label="Mastered" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="without_mastery" label="No mastery" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="retried" label="Retried" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="unfinished" label="Unfinished" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="never_started" label="Never started" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="minutes" label="Median time" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="turns" label="Median turns" sort={funnel.sort} onSort={funnel.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {funnel.rows.map((item) => {
              const name = exerciseName(item);
              return (
                <tr key={item.exercise_id}>
                  <td>
                    {name}
                    {!item.visible && (
                      <span className="report-flag" title={item.visibility_reason}>
                        not visible
                      </span>
                    )}
                  </td>
                  <td className="report-cell-numeric" title="Students who can see it">
                    {item.eligible_count}
                  </td>
                  <td className="report-cell-numeric" title="Students who opened it">
                    {item.started_count}
                  </td>
                  <td className="report-cell-numeric" title="Marked done by the student">
                    {item.marked_done_count}
                  </td>
                  <CountCell
                    value={item.completed_count}
                    roster={item.rosters?.completed}
                    title={`Assessed complete — ${name}`}
                    onOpen={onOpenRoster}
                    cellTitle="Judged complete by the extractor"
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
                  <CountCell
                    value={item.retried_count}
                    roster={item.rosters?.retried}
                    title={`Retried — ${name}`}
                    onOpen={onOpenRoster}
                    cellTitle="Students who opened it more than once"
                  />
                  <CountCell
                    value={item.unfinished_count}
                    roster={item.rosters?.unfinished}
                    title={`Unfinished sessions — ${name}`}
                    onOpen={onOpenRoster}
                    cellTitle="Sessions left unfinished, shallowest first"
                  />
                  <td className="report-cell-numeric">{item.never_started_count}</td>
                  <td className="report-cell-numeric">{formatMinutes(item.median_minutes)}</td>
                  <td className="report-cell-numeric">{item.median_turns ?? '—'}</td>
                </tr>
              );
            })}
            {funnel.rows.length === 0 && (
              <tr>
                <td colSpan={12}>No exercises match the current filters.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

    </>
  );
}
