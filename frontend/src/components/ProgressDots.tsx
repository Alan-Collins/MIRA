/**
 * The two completion signals on an exercise card, side by side.
 *
 * They answer different questions and must never be collapsed into one badge:
 *
 * - the *self* dot is the student's own claim, from their sessions and their
 *   "I'm finished" / Set Status choices;
 * - the *criteria* dot is the assessed verdict against the completion criteria
 *   the manager configured, derived from the summarizer's evidence.
 *
 * Fill geometry (empty / half / full) is shared so "how far along" reads the
 * same on both. Whose signal it is comes through twice over — hue, and the
 * target ring that only the criteria dot draws — so the pair stays legible
 * without colour.
 */

import { StateDot, type DotFill } from './StateDot';

export type ProgressState = 'not_started' | 'in_progress' | 'finished';
export type CompletionState = 'not_applicable' | 'none' | 'partial' | 'met';

export type Completion = {
  state: CompletionState;
  met_count: number;
  total_count: number;
};

// 'none' is the absent signal (nothing assessed), distinct from an empty dot
// (assessed, nothing met yet). Only these four of StateDot's fills apply here:
// there is no "needs work" verdict on an exercise, only how far it got.
type Fill = Extract<DotFill, 'none' | 'empty' | 'half' | 'full'>;

const SELF_FILL: Record<ProgressState, Fill> = {
  not_started: 'empty',
  in_progress: 'half',
  finished: 'full',
};

const SELF_LABEL: Record<ProgressState, string> = {
  not_started: 'Your progress: not started',
  in_progress: 'Your progress: in progress',
  finished: "Your progress: you marked this finished",
};

const CRITERIA_FILL: Record<CompletionState, Fill> = {
  not_applicable: 'none',
  none: 'empty',
  partial: 'half',
  met: 'full',
};

function criteriaLabel(completion: Completion): string {
  if (completion.state === 'not_applicable') {
    return 'Completion criteria: no completion criteria are set for this exercise';
  }
  // met_count/total_count are meaningful only for criterion-linked exercises;
  // other kinds report a bare met/unmet verdict, so quoting "0 of 0" would lie.
  const count = completion.total_count > 0
    ? ` (${completion.met_count} of ${completion.total_count} met)`
    : '';
  if (completion.state === 'met') return `Completion criteria: all met${count}`;
  if (completion.state === 'partial') return `Completion criteria: partly met${count}`;
  return `Completion criteria: not yet met${count}`;
}

function Dot({ kind, fill, label }: { kind: 'self' | 'criteria'; fill: Fill; label: string }) {
  // Only the criteria dot draws the target ring, so whose signal it is survives
  // in greyscale.
  return <StateDot variant={kind} fill={fill} label={label} target={kind === 'criteria'} />;
}

const NOT_APPLICABLE: Completion = { state: 'not_applicable', met_count: 0, total_count: 0 };

export function ProgressDots({
  state,
  completion,
}: {
  state: ProgressState;
  // Absent when talking to a backend that predates the field — treated as
  // "nothing assessed" rather than "nothing met".
  completion?: Completion | null;
}) {
  const assessed = completion ?? NOT_APPLICABLE;
  return (
    <span className="progress-dots">
      <Dot kind="self" fill={SELF_FILL[state]} label={SELF_LABEL[state]} />
      <Dot kind="criteria" fill={CRITERIA_FILL[assessed.state]} label={criteriaLabel(assessed)} />
    </span>
  );
}
