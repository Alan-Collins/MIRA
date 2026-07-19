// Per-criterion exercise-targeting status, shared by the exercise-authoring
// objective picker and the course-config "Approved objectives" panel so both
// surfaces color-code identically.
//
// The backend reports targeting per objective as `covered` plus an
// `untargeted_criteria` list (see `course/coverage.py`). Two conventions matter:
// an *uncovered* objective always yields `[]` (nothing is "orphaned" when no
// exercise targets it at all), and a covered objective whose exercise targets the
// whole objective — no criterion subset — also yields `[]`. So an empty list means
// "all targeted" only when the objective is covered.

export type UntargetedCriterion = { criterion_uid: string; label: string };

export function isCriterionTargeted(
  covered: boolean,
  untargeted: UntargetedCriterion[] | undefined,
  criterionUid: string,
): boolean {
  if (!covered) return false;
  return !(untargeted ?? []).some((c) => c.criterion_uid === criterionUid);
}

export function criterionTargetingClass(targeted: boolean): string {
  return `criterion-target criterion-target--${targeted ? 'targeted' : 'untargeted'}`;
}

export function criterionTargetingTitle(targeted: boolean): string {
  return targeted ? 'targeted by an exercise' : 'not targeted by any exercises';
}
