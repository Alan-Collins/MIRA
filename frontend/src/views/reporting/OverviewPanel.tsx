import type { AnalyticsOverview } from './types';

/**
 * Course-wide totals, and nothing else.
 *
 * This panel used to render `objectives.mastery_distribution` a second time —
 * the same array, the same four columns, the same sort accessor as Objective
 * reports, minus the evidence column. One dataset in two places drifts; the
 * distribution lives in Objective reports, where its counts can be drilled into.
 */
export function OverviewPanel({ overview }: { overview: AnalyticsOverview }) {
  return (
    <p className="reporting-totals">
      {overview.totals.student_count} students across {overview.totals.exercise_count} exercises and{' '}
      {overview.totals.session_count} analyzed sessions.
    </p>
  );
}
