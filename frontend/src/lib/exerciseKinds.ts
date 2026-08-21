/** Display labels for the *exercise* kinds (the `exercises.kind` column).
 *
 * Distinct from `ExerciseHistoryView`'s map, which labels *session* kinds
 * (`student`, `pair_coder`, …) — the two vocabularies do not line up, and
 * conflating them is what let the custom-exercise report render every
 * broken_code and predict_run row as "Pair Coding".
 */
export const EXERCISE_KIND_LABELS: Record<string, string> = {
  ta_office_hours: 'TA office hours',
  pair_coding: 'Pair coding',
  broken_code: 'Broken code',
  predict_run: 'Predict & run',
  ai_assisted_dev: 'AI-assisted development',
  test_out: 'Test out',
};

/** The label for an exercise kind, falling back to the raw value so an
 *  unrecognised kind shows as itself rather than silently as something else. */
export function exerciseKindLabel(kind: string): string {
  return EXERCISE_KIND_LABELS[kind] ?? kind;
}
