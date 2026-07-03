// Deterministic verb × exercise-kind/mode fit warnings for the manager exercise form.
// Mirrors the backend mentor-tool check (_validate_verb_fit) but is advisory (non-blocking)
// here: it nudges the manager, it does not stop a save. Some verb classes cannot be
// demonstrated in some exercise shapes, so the grader would cap them at `partial`.

import { normalizeVerb } from './verbs';

type Ref = { objective_slug: string; criterion_uids: string[] };
type ObjectiveWithCriteria = {
  slug: string;
  criteria?: { criterion_uid: string; verb?: string }[];
};

// Collect the distinct verbs across every targeted criterion. An empty criterion_uids
// list means the exercise targets all of that objective's criteria.
function selectedVerbs(refs: Ref[], objectives: ObjectiveWithCriteria[]): Set<string> {
  const bySlug = new Map(objectives.map((o) => [o.slug, o]));
  const verbs = new Set<string>();
  for (const ref of refs) {
    const obj = bySlug.get(ref.objective_slug);
    if (!obj) continue;
    const crits = obj.criteria ?? [];
    const selected = ref.criterion_uids.length
      ? crits.filter((c) => ref.criterion_uids.includes(c.criterion_uid))
      : crits;
    for (const c of selected) verbs.add(normalizeVerb(c.verb));
  }
  return verbs;
}

export function verbFitWarnings(
  kind: string,
  mode: string | null,
  refs: Ref[],
  objectives: ObjectiveWithCriteria[],
): string[] {
  const verbs = selectedVerbs(refs, objectives);
  const warnings: string[] = [];
  if (kind === 'pair_coding' && mode === 'navigator' && verbs.has('writes_implements')) {
    warnings.push(
      'A targeted criterion is writes/implements, but in navigator mode the AI writes the ' +
        'code — the student authors nothing, so that criterion caps at partial. Use driver mode.',
    );
  }
  if (kind === 'ta_office_hours') {
    if (verbs.has('writes_implements') || verbs.has('debugs_corrects')) {
      warnings.push(
        'A targeted criterion needs the student to author or fix code, but a TA office-hours ' +
          'session is talk-only, so it caps at partial. Use a pair_coding or broken_code exercise.',
      );
    }
    if (verbs.has('predicts_traces')) {
      warnings.push(
        'A targeted predicts/traces criterion in a talk-only session only counts if the student ' +
          'commits a prediction before the answer is revealed — otherwise it caps at partial.',
      );
    }
  }
  return warnings;
}
