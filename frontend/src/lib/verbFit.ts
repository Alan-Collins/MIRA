// Deterministic verb × exercise-kind/mode fit warnings for the manager exercise form.
// Mirrors the backend mentor-tool check (_validate_verb_fit) but is advisory (non-blocking)
// here: it nudges the manager, it does not stop a save. Some verb classes cannot be
// demonstrated in some exercise shapes, so the grader would cap them at `partial`.

import { normalizeVerb } from './verbs';

// Verbs requiring the student to author or fix code — a talk-only session can't show them.
const AUTHORING_VERBS = ['writes_implements', 'debugs_corrects'];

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
  if (kind === 'predict_run' && AUTHORING_VERBS.some((v) => verbs.has(v))) {
    warnings.push(
      'A targeted criterion needs the student to author or fix code, but a predict-and-run ' +
        'exercise shows the snippet read-only, so it caps at partial. Use a pair_coding or ' +
        'broken_code exercise.',
    );
  }
  if (kind === 'broken_code' && verbs.has('writes_implements')) {
    warnings.push(
      'A targeted writes/implements criterion in a broken-code session is evidenced by ' +
        'editing code that is already written. If the criterion asks for code composed from ' +
        'nothing it caps at partial — use a pair_coding exercise for it.',
    );
  }
  if (kind === 'ta_office_hours') {
    if (AUTHORING_VERBS.some((v) => verbs.has(v))) {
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

// The same rules read the other way round: for *one* criterion verb, does the exercise
// kind currently being authored have any hope of grading it? `verbFitWarnings` answers
// "is this exercise's target set a misfit" once a set has been picked; this answers
// "which of the criteria in front of me can this kind even reach", which is what the
// objectives reference panel needs while the author is still choosing a kind.
//
// Deliberately partial, and `null` means "no known misfit", not "this is the right kind".
// Four of the five kinds carry a rule; `ai_assisted_dev` carries none on purpose, since its
// student authors probe scripts and directs the repair of a tool they cannot read. The six
// discursive verbs (states/identifies/interprets/distinguishes/explains/literal) are
// reachable everywhere, so this matrix stays sparse by nature — see
// `backend/src/mira/course/verb_kind_fit.py`, which is authoritative and which this mirrors.

export type KindFit = { severity: 'blocking' | 'advisory'; message: string };

export function criterionKindFit(
  kind: string,
  mode: string | null,
  verb: string | null | undefined,
): KindFit | null {
  const v = normalizeVerb(verb);

  // Mode is a form field, so it is unknown until a form is open. Judging a pair
  // exercise without it would flag driver exercises that are perfectly fine.
  if (kind === 'pair_coding' && mode === 'navigator' && v === 'writes_implements') {
    return {
      severity: 'blocking',
      message:
        'In navigator mode the AI writes the code, so the student authors nothing — a ' +
        'writes/implements criterion can never reach mastery here. Use driver mode.',
    };
  }

  // Predict-and-run renders the snippet through a read-only SourceView — the view has
  // no editor at all — so an authoring verb is as unreachable as in a talk-only session.
  if (kind === 'predict_run' && AUTHORING_VERBS.includes(v)) {
    return {
      severity: 'blocking',
      message:
        'This criterion needs the student to author or fix code, but a predict-and-run ' +
        'exercise shows the snippet read-only — there is nothing for them to edit. Use a ' +
        'pair coding or broken code exercise.',
    };
  }

  // Advisory, not blocking: the student really does edit code here, so the verb is
  // evidenced — but only ever as a repair to something already written.
  if (kind === 'broken_code' && v === 'writes_implements') {
    return {
      severity: 'advisory',
      message:
        'A broken-code student edits code that is already written, so this criterion is ' +
        'evidenced as a repair rather than composition. If it asks for code written from ' +
        'nothing it caps at partial — use a pair coding exercise for it.',
    };
  }

  if (kind === 'ta_office_hours') {
    if (AUTHORING_VERBS.includes(v)) {
      return {
        severity: 'blocking',
        message:
          'This criterion needs the student to author or fix code, but a TA office-hours ' +
          'session is talk-only, so it can never reach mastery here. Use a pair coding or ' +
          'broken code exercise.',
      };
    }
    if (v === 'predicts_traces') {
      return {
        severity: 'advisory',
        message:
          'A predicts/traces criterion only counts in a talk-only session if the student ' +
          'commits a prediction before the answer is revealed — otherwise it caps at partial.',
      };
    }
  }

  return null;
}
