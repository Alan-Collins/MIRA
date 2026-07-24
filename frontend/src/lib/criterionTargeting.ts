// Exercise-targeting status, shared by the exercise-authoring objective picker
// and the course-config "Approved objectives" panel so both surfaces encode it
// identically.
//
// The backend reports targeting per objective as `covered` plus an
// `untargeted_criteria` list (see `course/coverage.py`). Two conventions matter:
// an *uncovered* objective always yields `[]` (nothing is "orphaned" when no
// exercise targets it at all), and a covered objective whose exercise targets the
// whole objective — no criterion subset — also yields `[]`. So an empty list means
// "all targeted" only when the objective is covered.
//
// Accessibility: state is conveyed by a glyph first and colour second — an
// ordinal ramp (filled/half/empty) across the three coverage states, plus a
// dash for `excluded`, which is not on that ramp. Measured with CIEDE2000 under simulated protanopia and
// deuteranopia, no three-hue palette keeps "partial" and "untargeted" apart — both
// are long-wavelength and collapse to dE < 6. The glyph is therefore the primary
// channel and colour is redundant reinforcement, per WCAG 1.4.1 "Use of Color".

export type UntargetedCriterion = { criterion_uid: string; label: string };

// `excluded` is not a rung on the targeted/partial/untargeted ladder: an
// objective excluded from practice is *meant* to have no exercise targeting it,
// so reporting it as a coverage gap misreads a deliberate authoring decision as
// a mistake. It gets its own glyph and a muted colour instead.
export type TargetingState = 'targeted' | 'partial' | 'untargeted' | 'excluded';

export function isCriterionTargeted(
  covered: boolean,
  untargeted: UntargetedCriterion[] | undefined,
  criterionUid: string,
): boolean {
  if (!covered) return false;
  return !(untargeted ?? []).some((c) => c.criterion_uid === criterionUid);
}

/** A single criterion is binary — it is either targeted or it is not. */
export function criterionState(
  covered: boolean,
  untargeted: UntargetedCriterion[] | undefined,
  criterionUid: string,
  practiceExcluded = false,
): TargetingState {
  if (practiceExcluded) return 'excluded';
  return isCriterionTargeted(covered, untargeted, criterionUid) ? 'targeted' : 'untargeted';
}

/** Rollup across an objective's criteria: all / some / none targeted. */
export function objectiveTargetingState(
  covered: boolean,
  untargeted: UntargetedCriterion[] | undefined,
  criteriaCount: number,
  practiceExcluded = false,
): TargetingState {
  // Checked before coverage: an excluded objective that some exercise still
  // targets is an authoring leftover, not "targeted" in any meaningful sense.
  if (practiceExcluded) return 'excluded';
  if (!covered) return 'untargeted';
  const gaps = (untargeted ?? []).length;
  if (gaps === 0) return 'targeted';
  // A stale criterion subset can leave a "covered" objective with nothing live
  // actually targeted; report that honestly rather than as partial progress.
  if (criteriaCount > 0 && gaps >= criteriaCount) return 'untargeted';
  return 'partial';
}

export function targetingClass(state: TargetingState): string {
  return `criterion-target criterion-target--${state}`;
}

const GLYPHS: Record<TargetingState, string> = {
  targeted: '●',
  partial: '◐',
  untargeted: '○',
  // Deliberately off the filled/half/empty ramp — excluded is not "less
  // targeted than none", it is a different question entirely.
  excluded: '—',
};

export function targetingGlyph(state: TargetingState): string {
  return GLYPHS[state];
}

const TITLES: Record<TargetingState, string> = {
  targeted: 'targeted by an exercise',
  partial: 'partially targeted — some criteria are not targeted by any exercises',
  untargeted: 'not targeted by any exercises',
  excluded: 'excluded from practice — no exercise needs to target it',
};

export function targetingTitle(state: TargetingState): string {
  return TITLES[state];
}

const SHORT_LABELS: Record<TargetingState, string> = {
  targeted: 'targeted',
  partial: 'partially targeted',
  untargeted: 'not targeted',
  excluded: 'excluded from practice',
};

/** Terse form for screen readers — the glyph is aria-hidden, so this is how the
 *  state reaches assistive tech. Kept short because it lands inside the
 *  accessible name of the row it annotates. */
export function targetingShortLabel(state: TargetingState): string {
  return SHORT_LABELS[state];
}
