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
// Accessibility: state is conveyed by an ordinal glyph (filled/half/empty) first
// and colour second. Measured with CIEDE2000 under simulated protanopia and
// deuteranopia, no three-hue palette keeps "partial" and "untargeted" apart — both
// are long-wavelength and collapse to dE < 6. The glyph is therefore the primary
// channel and colour is redundant reinforcement, per WCAG 1.4.1 "Use of Color".

export type UntargetedCriterion = { criterion_uid: string; label: string };

export type TargetingState = 'targeted' | 'partial' | 'untargeted';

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
): TargetingState {
  return isCriterionTargeted(covered, untargeted, criterionUid) ? 'targeted' : 'untargeted';
}

/** Rollup across an objective's criteria: all / some / none targeted. */
export function objectiveTargetingState(
  covered: boolean,
  untargeted: UntargetedCriterion[] | undefined,
  criteriaCount: number,
): TargetingState {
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
};

export function targetingGlyph(state: TargetingState): string {
  return GLYPHS[state];
}

const TITLES: Record<TargetingState, string> = {
  targeted: 'targeted by an exercise',
  partial: 'partially targeted — some criteria are not targeted by any exercises',
  untargeted: 'not targeted by any exercises',
};

export function targetingTitle(state: TargetingState): string {
  return TITLES[state];
}

const SHORT_LABELS: Record<TargetingState, string> = {
  targeted: 'targeted',
  partial: 'partially targeted',
  untargeted: 'not targeted',
};

/** Terse form for screen readers — the glyph is aria-hidden, so this is how the
 *  state reaches assistive tech. Kept short because it lands inside the
 *  accessible name of the row it annotates. */
export function targetingShortLabel(state: TargetingState): string {
  return SHORT_LABELS[state];
}
