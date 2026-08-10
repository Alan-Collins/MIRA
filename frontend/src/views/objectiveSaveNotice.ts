// What to tell a manager after saving an objective whose criteria changed.
//
// Editing a rubric reaches further than the objective row. Deleting a criterion strips
// its uid out of every exercise that targeted it, and deletes the evidence students
// recorded against it — both correct, neither predictable from the edit itself. Two
// consequences are worth spelling out rather than counting:
//
//   * an exercise left targeting no criterion of the objective stops counting towards
//     coverage, so it is named outright;
//   * student evidence is gone for good, so the number of students affected is stated
//     in those words.

type PrunedExercise = { id: number; title: string; unlinked_objective_slugs: string[] };

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

export function objectiveSaveNotice(payload: unknown): string | null {
  const data = (payload ?? {}) as {
    pruned_exercises?: unknown;
    resettled_students?: unknown;
  };
  const pruned: PrunedExercise[] = Array.isArray(data.pruned_exercises)
    ? (data.pruned_exercises as PrunedExercise[])
    : [];
  const students =
    typeof data.resettled_students === 'number' && data.resettled_students > 0
      ? data.resettled_students
      : 0;
  if (pruned.length === 0 && students === 0) return null;

  const parts: string[] = [];
  if (pruned.length > 0) {
    parts.push(`Removing that criterion updated ${plural(pruned.length, 'exercise')} that targeted it.`);
    const unlinked = pruned.filter((e) => (e.unlinked_objective_slugs ?? []).length > 0);
    if (unlinked.length > 0) {
      const names = unlinked.map((e) => e.title).join(', ');
      parts.push(
        `${names} no longer targets any criterion of this objective, so it does not count` +
          ' towards coverage — retarget it, or exclude the objective from practice.',
      );
    }
  }
  if (students > 0) {
    parts.push(
      `The evidence ${plural(students, 'student')} had recorded against it was deleted, and` +
        ' their progress on this objective has been recalculated without it.',
    );
  }
  return parts.join(' ');
}
