/**
 * One exercise, end to end — the unit a manager decides about: keep it,
 * rewrite its brief, re-scope it, or reteach what it targets.
 *
 * Every learning column reads **this exercise's own evidence** over the criteria
 * it targets. They used to read the student's course-wide objective status,
 * which an open misconception anywhere overrides — so a student who demonstrated
 * the idea *and* surfaced a misconception in one session showed as "No
 * mastery". Demonstration and misconceptions are separate columns now, and a
 * student can count in both: that is the exercise working twice.
 *
 * The exercise name opens the criterion breakdown behind the row's
 * demonstrated columns. Counts are students unless a header says otherwise.
 */

import { Fragment, useState } from 'react';
import { CountCell } from '../../components/manager/CountCell';
import { ReportSection } from '../../components/manager/ReportSection';
import { SortableTh } from '../../components/manager/SortableTh';
import { useReportTable } from './useReportTable';
import type { ReportFilters, SortValue } from './tableTools';
import type { Engagement, FunnelCriterion, FunnelRow, RosterEntry } from './types';

type OpenRoster = (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;

const exerciseName = (row: { exercise_title: string | null; exercise_id: number }) =>
  row.exercise_title ?? `Exercise ${row.exercise_id}`;

const funnelAccessor = (row: FunnelRow, key: string): SortValue => {
  switch (key) {
    case 'exercise': return exerciseName(row);
    case 'eligible': return row.eligible_count;
    case 'started': return row.started_count;
    case 'not_started': return row.not_started_count;
    case 'marked_done': return row.marked_done_count;
    case 'completed': return row.completion_applicable ? row.completed_count : null;
    case 'restarted': return row.restarted_count;
    case 'not_finished': return row.not_finished_count;
    case 'assessed': return row.assessed_count;
    case 'all': return row.demonstration_applicable ? row.demonstrated_all_count : null;
    case 'some': return row.demonstration_applicable ? row.demonstrated_some_count : null;
    case 'none': return row.demonstration_applicable ? row.demonstrated_none_count : null;
    case 'misconception': return row.misconception_count;
    case 'mentor_help': return row.mentor_help_count;
    case 'tests': return row.demonstration_applicable ? row.passed_without_demonstration_count : null;
    case 'minutes': return row.median_minutes;
    default: return row.median_turns;
  }
};

const EMPTY: Engagement = { at: '', funnel: [] };

function formatMinutes(value: number | null): string {
  if (value === null) return '—';
  if (value < 60) return `${Math.round(value)}m`;
  return `${Math.floor(value / 60)}h ${Math.round(value % 60)}m`;
}

/** A count that only means something when the exercise defines what it counts. */
function MaybeCount({
  applicable,
  value,
  roster,
  title,
  cellTitle,
  onOpen,
}: {
  applicable: boolean;
  value: number;
  roster: RosterEntry[] | undefined;
  title: string;
  cellTitle: string;
  onOpen: OpenRoster;
}) {
  if (!applicable) {
    return <td className="report-cell-numeric text-muted" title={cellTitle}>—</td>;
  }
  return <CountCell value={value} roster={roster} title={title} cellTitle={cellTitle} onOpen={onOpen} />;
}

const CRITERION_COLUMNS: { key: keyof FunnelCriterion['counts']; label: string }[] = [
  { key: 'mastered', label: 'Mastered' },
  { key: 'partial', label: 'Partial' },
  { key: 'struggling', label: 'Struggling' },
  { key: 'not_observed', label: 'Not observed' },
  { key: 'misconception', label: 'Misconception' },
];

function CriterionBreakdown({ row, onOpen }: { row: FunnelRow; onOpen: OpenRoster }) {
  const name = exerciseName(row);
  if (row.criteria.length === 0) {
    return <p className="text-muted">This exercise targets no mastery criteria.</p>;
  }
  return (
    <table className="reporting-table report-criterion-breakdown" aria-label={`Criteria — ${name}`}>
      <thead>
        <tr>
          <th scope="col">Criterion</th>
          {CRITERION_COLUMNS.map((col) => (
            <th key={col.key} scope="col" className="report-th-numeric">{col.label}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {row.criteria.map((criterion) => (
          <tr key={criterion.criterion_id}>
            <td>{criterion.criterion_label}</td>
            {CRITERION_COLUMNS.map((col) => (
              <CountCell
                key={col.key}
                value={criterion.counts[col.key]}
                roster={criterion.rosters[col.key]}
                title={`${col.label} — ${criterion.criterion_label}`}
                onOpen={onOpen}
              />
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

type Props = {
  engagement: Engagement | undefined;
  filters: ReportFilters;
  hideEmpty: boolean;
  onOpenRoster: OpenRoster;
};

const COLUMN_COUNT = 17;

export function EngagementPanel({ engagement, filters, hideEmpty, onOpenRoster }: Props) {
  const data = engagement ?? EMPTY;
  const funnel = useReportTable(data.funnel, filters, funnelAccessor);
  const [expanded, setExpanded] = useState<number | null>(null);
  const th = (sortKey: string, label: string, numeric = true) => (
    <SortableTh sortKey={sortKey} label={label} sort={funnel.sort} onSort={funnel.onSort} numeric={numeric} />
  );

  return (
    <ReportSection id="exercise-funnel" title="Per exercise" count={funnel.count} hideWhenEmpty={hideEmpty} defaultOpen>
      <p className="report-section-note">
        One exercise end to end. Eligible counts the students who can see it
        {data.at ? ` as of ${new Date(data.at).toLocaleString()}` : ''}; <strong>not started</strong>{' '}
        counts only students who use MIRA. <strong>Marked done</strong> is the student's own flag;{' '}
        <strong>assessed complete</strong> is the verdict their exercise card shows. The learning
        columns read this exercise's own evidence over the criteria it targets: all, some, or none
        demonstrated, out of the students assessed so far. <strong>Misconception surfaced</strong>{' '}
        overlaps them — a student can show the idea and a wrong belief in one session. Open an
        exercise to see its criteria.
      </p>
      <table className="reporting-table">
        <thead>
          <tr className="report-th-groups">
            <th scope="colgroup" />
            <th scope="colgroup" colSpan={3}>Reach</th>
            <th scope="colgroup" colSpan={4}>Progress</th>
            <th scope="colgroup" colSpan={7}>Learning</th>
            <th scope="colgroup" colSpan={2}>Effort</th>
          </tr>
          <tr>
            {th('exercise', 'Exercise', false)}
            {th('eligible', 'Eligible')}
            {th('started', 'Started')}
            {th('not_started', 'Not started')}
            {th('marked_done', 'Marked done')}
            {th('completed', 'Assessed complete')}
            {th('restarted', 'Restarted')}
            {th('not_finished', 'Not finished')}
            {th('assessed', 'Assessed')}
            {th('all', 'All')}
            {th('some', 'Some')}
            {th('none', 'None')}
            {th('misconception', 'Misconception surfaced')}
            {th('mentor_help', 'Mentor help')}
            {th('tests', 'Tests passed, none shown')}
            {th('minutes', 'Median time / session')}
            {th('turns', 'Median turns / session')}
          </tr>
        </thead>
        <tbody>
          {funnel.rows.map((item) => {
            const name = exerciseName(item);
            const open = expanded === item.exercise_id;
            const rosters = item.rosters;
            return (
              <Fragment key={item.exercise_id}>
                <tr className={open ? 'reporting-row--selected' : undefined}>
                  <td>
                    <button
                      type="button"
                      className="report-expand-button"
                      aria-expanded={open}
                      onClick={() => setExpanded(open ? null : item.exercise_id)}
                    >
                      <span aria-hidden="true">{open ? '▾' : '▸'}</span> {name}
                    </button>
                    {!item.visible && (
                      <span className="report-flag" title={item.visibility_reason}>
                        not visible
                      </span>
                    )}
                  </td>
                  <td className="report-cell-numeric" title="Students who can see it">{item.eligible_count}</td>
                  <td className="report-cell-numeric" title="Students who opened it">{item.started_count}</td>
                  <CountCell
                    value={item.not_started_count}
                    roster={rosters?.not_started}
                    title={`Not started — ${name}`}
                    cellTitle="Students who use MIRA and can see it, but have not opened it"
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.marked_done_count}
                    roster={rosters?.marked_done}
                    title={`Marked done — ${name}`}
                    cellTitle="Marked done by the student"
                    onOpen={onOpenRoster}
                  />
                  <MaybeCount
                    applicable={item.completion_applicable}
                    value={item.completed_count}
                    roster={rosters?.completed}
                    title={`Assessed complete — ${name}`}
                    cellTitle="Assessed complete"
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.restarted_count}
                    roster={rosters?.restarted}
                    title={`Restarted — ${name}`}
                    cellTitle="Students who restarted the same exercise or topic"
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.not_finished_count}
                    roster={rosters?.not_finished}
                    title={`Not finished — ${name}`}
                    cellTitle="Started, but neither marked done nor assessed complete"
                    onOpen={onOpenRoster}
                  />
                  <td className="report-cell-numeric" title="Students whose sessions have been assessed">
                    {item.assessed_count}
                  </td>
                  <MaybeCount
                    applicable={item.demonstration_applicable}
                    value={item.demonstrated_all_count}
                    roster={rosters?.demonstrated_all}
                    title={`Demonstrated all — ${name}`}
                    cellTitle="Demonstrated all targeted criteria"
                    onOpen={onOpenRoster}
                  />
                  <MaybeCount
                    applicable={item.demonstration_applicable}
                    value={item.demonstrated_some_count}
                    roster={rosters?.demonstrated_some}
                    title={`Demonstrated some — ${name}`}
                    cellTitle="Demonstrated some targeted criteria, or all only with mentor help"
                    onOpen={onOpenRoster}
                  />
                  <MaybeCount
                    applicable={item.demonstration_applicable}
                    value={item.demonstrated_none_count}
                    roster={rosters?.demonstrated_none}
                    title={`Demonstrated none — ${name}`}
                    cellTitle="Demonstrated none of the targeted criteria"
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.misconception_count}
                    roster={rosters?.misconception}
                    title={`Misconception surfaced — ${name}`}
                    cellTitle="Students who surfaced a misconception here"
                    onOpen={onOpenRoster}
                  />
                  <CountCell
                    value={item.mentor_help_count}
                    roster={rosters?.mentor_help}
                    title={`Mentor help — ${name}`}
                    cellTitle="Students who opened the mentor mid-exercise"
                    onOpen={onOpenRoster}
                  />
                  <MaybeCount
                    applicable={item.demonstration_applicable}
                    value={item.passed_without_demonstration_count}
                    roster={rosters?.passed_without_demonstration}
                    title={`Hidden tests passed, none shown — ${name}`}
                    cellTitle={`Passed the hidden tests but demonstrated none of the targeted criteria (${item.tests_passed_count} passed)`}
                    onOpen={onOpenRoster}
                  />
                  <td className="report-cell-numeric">{formatMinutes(item.median_minutes)}</td>
                  <td className="report-cell-numeric">{item.median_turns ?? '—'}</td>
                </tr>
                {open && (
                  <tr className="report-row-detail">
                    <td colSpan={COLUMN_COUNT}>
                      <CriterionBreakdown row={item} onOpen={onOpenRoster} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
          {funnel.rows.length === 0 && (
            <tr>
              <td colSpan={COLUMN_COUNT}>No exercises match the current filters.</td>
            </tr>
          )}
        </tbody>
      </table>
    </ReportSection>
  );
}
