/**
 * What is wrong right now, and where to go about it.
 *
 * Overview used to render `objectives.mastery_distribution` a second time — the
 * same array, the same columns, the same sort accessor as Objective reports.
 * A landing page for a reporting section should not be a copy of one of its
 * tables; it should be the handful of numbers that send a manager somewhere.
 *
 * Every figure here is derived from what its own section already computed, so
 * the page cannot disagree with itself, and every one is clickable through to
 * the section that explains it.
 */

import type { AnalyticsOverview, ReportSectionId } from './types';

type Counter = {
  key: keyof NonNullable<AnalyticsOverview['headline']>;
  label: string;
  hint: string;
  section: ReportSectionId;
};

// Ordered by how directly a manager can act: people first, then the material,
// then the authoring faults.
const COUNTERS: Counter[] = [
  {
    key: 'students_needing_attention',
    label: 'Students needing attention',
    hint: 'At least one objective at risk, or a regression.',
    section: 'needs-attention',
  },
  {
    key: 'never_assessed_students',
    label: 'Students never assessed',
    hint: 'No evidence anywhere — they may never have engaged.',
    section: 'needs-attention',
  },
  {
    key: 'open_misconceptions',
    label: 'Open misconceptions',
    hint: 'Recorded and not since resolved.',
    section: 'objective-reports',
  },
  {
    key: 'objectives_with_regressions',
    label: 'Objectives with regressions',
    hint: 'Students who held the concept and lost it.',
    section: 'objective-reports',
  },
  {
    key: 'exercises_completed_without_mastery',
    label: 'Exercises completed without mastery',
    hint: 'Finished by students who learned nothing measurable.',
    section: 'engagement',
  },
  {
    key: 'hidden_tests_passed_without_mastery',
    label: 'Hidden tests passing without mastery',
    hint: 'The tests and the criteria disagree.',
    section: 'objective-reports',
  },
];

export function OverviewPanel({
  overview,
  onGoToSection,
}: {
  overview: AnalyticsOverview;
  onGoToSection: (section: ReportSectionId) => void;
}) {
  const headline = overview.headline;
  return (
    <>
      {headline && (
        <div className="overview-counters">
          {COUNTERS.map((counter) => {
            const value = headline[counter.key] ?? 0;
            return (
              <button
                key={counter.key}
                type="button"
                className="overview-counter"
                // A zero is the good news, and dropping the counter would make
                // the page look unfinished rather than clear.
                data-tone={value > 0 ? 'attention' : 'clear'}
                onClick={() => onGoToSection(counter.section)}
              >
                <span className="overview-counter__value">{value}</span>
                <span className="overview-counter__label">{counter.label}</span>
                <span className="overview-counter__hint">{counter.hint}</span>
              </button>
            );
          })}
        </div>
      )}
      <p className="reporting-totals">
        {overview.totals.student_count} students across {overview.totals.exercise_count} exercises and{' '}
        {overview.totals.session_count} analyzed sessions.
      </p>
    </>
  );
}
