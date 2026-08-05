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

import { Tooltip } from './Tooltip';

// Fast enough that a passing hover explains the dot, slow enough that dragging
// the pointer across a row of cards doesn't flash tooltips.
const HOVER_DELAY_MS = 500;

export type ProgressState = 'not_started' | 'in_progress' | 'finished';
export type CompletionState = 'not_applicable' | 'none' | 'partial' | 'met';

export type Completion = {
  state: CompletionState;
  met_count: number;
  total_count: number;
};

// 'none' is the absent signal (nothing assessed), distinct from an empty dot
// (assessed, nothing met yet).
type Fill = 'none' | 'empty' | 'half' | 'full';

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
  return (
    // Our own tooltip rather than a native `title`: the browser sits on a title
    // for a second or two, long enough that the dots read as unexplained.
    <Tooltip text={label} delay={HOVER_DELAY_MS}>
      <span
        className={`progress-dot progress-dot--${kind}`}
        data-fill={fill}
        role="img"
        aria-label={label}
      >
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false">
          {kind === 'criteria' && (
            <circle className="progress-dot__target" cx="8" cy="8" r="7" />
          )}
          {fill === 'none' ? (
            <line className="progress-dot__na" x1="4.5" y1="8" x2="11.5" y2="8" />
          ) : (
            <>
              <circle className="progress-dot__ring" cx="8" cy="8" r="4.5" />
              {fill === 'half' && (
                <path className="progress-dot__fill" d="M8 3.5 A4.5 4.5 0 0 1 8 12.5 Z" />
              )}
              {fill === 'full' && <circle className="progress-dot__fill" cx="8" cy="8" r="4.5" />}
            </>
          )}
        </svg>
      </span>
    </Tooltip>
  );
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
