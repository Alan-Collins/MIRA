/**
 * Who started an exercise, who finished it, and who came back.
 *
 * The funnel's denominator is visibility-aware: "never started" counts the
 * students who can *see* the exercise right now, through the same date gating
 * the student routes use. That makes the figure move as windows open and close,
 * which is why the panel states the moment it was evaluated at — a number that
 * silently changes underneath a reader is worse than one that says when it was
 * true.
 */

import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { displayUserName, renderEvidenceAnchor } from './shared';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { AbandonedRow, Engagement, FunnelRow, RepeatAttemptRow } from './types';

const exerciseName = (row: { exercise_title: string | null; exercise_id: number }) =>
  row.exercise_title ?? `Exercise ${row.exercise_id}`;

const funnelAccessor = (row: FunnelRow, key: string): SortValue => {
  if (key === 'exercise') return exerciseName(row);
  if (key === 'eligible') return row.eligible_count;
  if (key === 'started') return row.started_count;
  if (key === 'finished') return row.finished_count;
  if (key === 'never_started') return row.never_started_count;
  if (key === 'minutes') return row.median_minutes;
  return row.median_turns;
};

const repeatAccessor = (row: RepeatAttemptRow, key: string): SortValue => {
  if (key === 'exercise') return exerciseName(row);
  if (key === 'student') return displayUserName(row);
  return row.attempt_count;
};

const abandonedAccessor = (row: AbandonedRow, key: string): SortValue => {
  if (key === 'exercise') return exerciseName(row);
  if (key === 'student') return displayUserName(row);
  if (key === 'turns') return row.turns;
  if (key === 'ran') return row.ran_code ? 1 : 0;
  return row.created_at;
};

const EMPTY: Engagement = { at: '', funnel: [], repeat_attempts: [], abandoned: [] };

function formatMinutes(value: number | null): string {
  if (value === null) return '—';
  if (value < 60) return `${Math.round(value)}m`;
  return `${Math.floor(value / 60)}h ${Math.round(value % 60)}m`;
}

type Props = {
  engagement: Engagement | undefined;
  filters: ReportFilters;
  hideEmpty: boolean;
};

export function EngagementPanel({ engagement, filters, hideEmpty }: Props) {
  const data = engagement ?? EMPTY;
  const funnel = useReportTable(data.funnel, filters, funnelAccessor);
  const repeats = useReportTable(data.repeat_attempts, filters, repeatAccessor);
  const abandoned = useReportTable(data.abandoned, filters, abandonedAccessor);

  return (
    <>
      <ReportSection
        id="exercise-funnel"
        title="Exercise funnel"
        count={funnel.count}
        hideWhenEmpty={hideEmpty}
        defaultOpen
      >
        <p className="report-section-note">
          Eligible counts the students who can see the exercise
          {data.at ? ` as of ${new Date(data.at).toLocaleString()}` : ''}. An exercise whose
          window has closed has none, rather than the whole cohort.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="exercise" label="Exercise" sort={funnel.sort} onSort={funnel.onSort} />
              <SortableTh sortKey="eligible" label="Eligible" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="started" label="Started" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="finished" label="Finished" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="never_started" label="Never started" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="minutes" label="Median time" sort={funnel.sort} onSort={funnel.onSort} numeric />
              <SortableTh sortKey="turns" label="Median turns" sort={funnel.sort} onSort={funnel.onSort} numeric />
            </tr>
          </thead>
          <tbody>
            {funnel.rows.map((item) => (
              <tr key={item.exercise_id}>
                <td>
                  {exerciseName(item)}
                  {!item.visible && (
                    <span className="report-flag" title={item.visibility_reason}>
                      not visible
                    </span>
                  )}
                </td>
                <td className="report-cell-numeric">{item.eligible_count}</td>
                <td className="report-cell-numeric">{item.started_count}</td>
                <td className="report-cell-numeric">{item.finished_count}</td>
                <td className="report-cell-numeric">{item.never_started_count}</td>
                <td className="report-cell-numeric">{formatMinutes(item.median_minutes)}</td>
                <td className="report-cell-numeric">{item.median_turns ?? '—'}</td>
              </tr>
            ))}
            {funnel.rows.length === 0 && (
              <tr>
                <td colSpan={7}>No exercises match the current filters.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="repeat-attempts"
        title="Repeat attempts"
        count={repeats.count}
        totalCount={repeats.total}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          Students who opened the same exercise more than once. A long tail is either
          someone struggling or an exercise that does not close out cleanly — the transcript
          says which.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="exercise" label="Exercise" sort={repeats.sort} onSort={repeats.onSort} />
              <SortableTh sortKey="student" label="Student" sort={repeats.sort} onSort={repeats.onSort} />
              <SortableTh sortKey="attempts" label="Attempts" sort={repeats.sort} onSort={repeats.onSort} numeric />
              <th>Status</th>
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            {repeats.rows.map((item) => (
              <tr key={`${item.exercise_id}-${item.user_id}`}>
                <td>{exerciseName(item)}</td>
                <td>{displayUserName(item)}</td>
                <td className="report-cell-numeric">{item.attempt_count}</td>
                <td>{item.current_status?.replaceAll('_', ' ') ?? '—'}</td>
                <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
              </tr>
            ))}
            {repeats.rows.length === 0 && (
              <tr>
                <td colSpan={5}>Nobody has retried an exercise.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>

      <ReportSection
        id="abandoned-sessions"
        title="Unfinished sessions"
        count={abandoned.count}
        totalCount={abandoned.total}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          Shallowest first. “Ran code” answers the sharpest question about an abandoned
          session — whether the student ever got as far as trying anything.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <SortableTh sortKey="exercise" label="Exercise" sort={abandoned.sort} onSort={abandoned.onSort} />
              <SortableTh sortKey="student" label="Student" sort={abandoned.sort} onSort={abandoned.onSort} />
              <SortableTh sortKey="turns" label="Turns" sort={abandoned.sort} onSort={abandoned.onSort} numeric />
              <SortableTh sortKey="ran" label="Ran code" sort={abandoned.sort} onSort={abandoned.onSort} />
              <th>Evidence</th>
            </tr>
          </thead>
          <tbody>
            {abandoned.rows.map((item) => (
              <tr key={item.conv_id}>
                <td>{exerciseName(item)}</td>
                <td>{displayUserName(item)}</td>
                <td className="report-cell-numeric">{item.turns}</td>
                <td>{item.ran_code ? 'yes' : 'no'}</td>
                <td>{renderEvidenceAnchor('Transcript', item.evidence_link)}</td>
              </tr>
            ))}
            {abandoned.rows.length === 0 && (
              <tr>
                <td colSpan={5}>Every started session was finished.</td>
              </tr>
            )}
          </tbody>
        </table>
      </ReportSection>
    </>
  );
}
