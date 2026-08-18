/**
 * A student's mastery of one objective, or of one criterion within it.
 *
 * Same circle as the exercise-card progress dots (see StateDot), because a
 * student should not have to learn two indicator languages: the fill answers
 * "how far along", and the wording — *Mastered*, *In progress*, *Needs work*,
 * *Not started* — is in the accessible name and the hover tooltip rather than
 * printed beside it.
 *
 * `struggling` and `misconception` are off the progress axis: they are not
 * "less progress", so they take the `attention` fill instead of a paler empty
 * dot, and both say "Needs work" (the difference between them is the
 * assessor's business, not something a student can act on differently).
 */

import { StateDot, type DotFill } from './StateDot';

type Look = { fill: DotFill; variant: string; word: string };

const OBJECTIVE_LOOK: Record<string, Look> = {
  mastered: { fill: 'full', variant: 'mastered', word: 'Mastered' },
  partial: { fill: 'half', variant: 'partial', word: 'In progress' },
  struggling: { fill: 'attention', variant: 'attention', word: 'Needs work' },
  misconception: { fill: 'attention', variant: 'attention', word: 'Needs work' },
  untouched: { fill: 'empty', variant: 'idle', word: 'Not started' },
  // An objective reads `not_observed` when its criteria were targeted but every
  // event was inconclusive, and `untouched` when there is no evidence row at
  // all. Both are "you haven't shown me this yet", so the objective dot says
  // the same thing for both; the criteria breakdown below keeps them apart.
  not_observed: { fill: 'empty', variant: 'idle', word: 'Not started' },
};

// A criterion has no `untouched`, so there `not_observed` is the state that
// carries meaning and keeps its own wording.
const CRITERION_LOOK: Record<string, Look> = {
  ...OBJECTIVE_LOOK,
  not_observed: { fill: 'empty', variant: 'idle', word: 'Not observed' },
};

const OPTED_OUT: Look = { fill: 'none', variant: 'idle', word: 'Opted out' };

export function MasteryDot({
  state,
  scope = 'objective',
  optedOut = false,
}: {
  /** Backend mastery state; an unrecognised value is named rather than dropped. */
  state: string;
  scope?: 'objective' | 'criterion';
  optedOut?: boolean;
}) {
  const table = scope === 'criterion' ? CRITERION_LOOK : OBJECTIVE_LOOK;
  const look = optedOut
    ? OPTED_OUT
    : (table[state] ?? { fill: 'empty' as DotFill, variant: 'idle', word: state });
  return <StateDot variant={look.variant} fill={look.fill} label={`Mastery: ${look.word}`} />;
}
