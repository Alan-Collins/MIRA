// Mastery-criterion verb vocabulary — mirrors backend/src/mira/course/verbs.py.
// The verb is a structured field chosen at authoring time; it fixes the evidence floor
// the grader applies. Keep this list in sync with the backend enum.

export const LITERAL_VERB = 'literal';
export type Verb =
  | 'states_defines'
  | 'writes_implements'
  | 'predicts_traces'
  | 'identifies_locates'
  | 'interprets'
  | 'distinguishes_chooses'
  | 'explains_justifies'
  | 'debugs_corrects'
  | 'literal';

// Display order + human labels for the <select>.
export const VERB_OPTIONS: { value: Verb; label: string }[] = [
  { value: 'states_defines', label: 'states / defines — recalls a fact in their own words' },
  { value: 'writes_implements', label: 'writes / implements — authors (or modifies) code' },
  { value: 'predicts_traces', label: 'predicts / traces — states the outcome before it is revealed' },
  { value: 'identifies_locates', label: 'identifies / locates — singles out an element in a given artifact' },
  { value: 'interprets', label: 'interprets — reads output/data/an error and states its meaning' },
  { value: 'distinguishes_chooses', label: 'distinguishes / chooses — picks between options and justifies' },
  { value: 'explains_justifies', label: 'explains / justifies — gives the mechanism / the why' },
  { value: 'debugs_corrects', label: 'debugs / corrects — fixes an error and names its cause' },
  { value: 'literal', label: 'literal — the label itself carries the bar' },
];

const VALID: ReadonlySet<string> = new Set(VERB_OPTIONS.map((o) => o.value));

const LABEL_BY_VERB: ReadonlyMap<Verb, string> = new Map(
  VERB_OPTIONS.map((o) => [o.value, o.label]),
);

// Full option label, e.g. "writes / implements — authors (or modifies) code".
export function verbFullLabel(verb: string | null | undefined): string {
  return LABEL_BY_VERB.get(normalizeVerb(verb)) ?? LABEL_BY_VERB.get(LITERAL_VERB)!;
}

// Just the verb name, e.g. "writes / implements" (the text before the em-dash).
export function verbShortLabel(verb: string | null | undefined): string {
  return verbFullLabel(verb).split('—')[0].trim();
}

export function isValidVerb(verb: string | null | undefined): verb is Verb {
  return !!verb && VALID.has(verb);
}

export function normalizeVerb(verb: string | null | undefined): Verb {
  if (!verb) return LITERAL_VERB;
  const v = verb.trim().toLowerCase();
  return (VALID.has(v) ? v : LITERAL_VERB) as Verb;
}

// Leading auxiliaries/fillers skipped when locating the verb.
const FILLER = new Set([
  'student', 'is', 'are', 'can', 'could', 'should', 'must', 'will', 'would',
  'be', 'able', 'to', 'then', 'also', 'correctly', 'independently', 'unaided',
  'the', 'a', 'an',
]);

const LEADING_VERB_TO_CLASS: Record<string, Verb> = {};
function register(cls: Verb, ...tokens: string[]) {
  for (const t of tokens) LEADING_VERB_TO_CLASS[t] = cls;
}
register('states_defines', 'states', 'state', 'defines', 'define', 'describes', 'describe', 'names', 'name', 'recalls', 'recall', 'lists', 'list', 'summarizes', 'summarize');
register('writes_implements', 'writes', 'write', 'implements', 'implement', 'codes', 'code', 'modifies', 'modify', 'extends', 'extend', 'refactors', 'refactor', 'adds', 'add', 'creates', 'create', 'builds', 'build', 'constructs', 'construct');
register('predicts_traces', 'predicts', 'predict', 'traces', 'trace');
register('identifies_locates', 'identifies', 'identify', 'locates', 'locate', 'finds', 'find', 'points', 'point', 'selects', 'select', 'recognizes', 'recognize', 'spots', 'spot');
register('interprets', 'interprets', 'interpret', 'reads', 'read');
register('distinguishes_chooses', 'distinguishes', 'distinguish', 'chooses', 'choose', 'compares', 'compare', 'contrasts', 'contrast', 'differentiates', 'differentiate');
register('explains_justifies', 'explains', 'explain', 'justifies', 'justify', 'argues', 'argue');
register('debugs_corrects', 'debugs', 'debug', 'corrects', 'correct', 'fixes', 'fix', 'diagnoses', 'diagnose');

// Best-effort suggestion of a verb from a label's leading verb; unrecognised → literal.
export function inferVerb(label: string): Verb {
  const tokens = (label || '').toLowerCase().match(/[a-z0-9']+/g) || [];
  for (const tok of tokens) {
    if (FILLER.has(tok)) continue;
    return LEADING_VERB_TO_CLASS[tok] ?? LITERAL_VERB;
  }
  return LITERAL_VERB;
}

// The verb a criterion should carry after its label is edited from `prevLabel` to
// `nextLabel`. Rewriting the label's main verb re-runs inference, so an author who
// swaps "explains" for "implements" cannot leave a stale verb behind; edits that do
// not move the inferred verb keep whatever is stored, so a deliberate override (or an
// extraction-pipeline verb the label never implied) survives rewording. Applied per
// keystroke, so mid-edit states that infer nothing simply hold the current verb.
export function syncVerbToLabel(
  prevLabel: string,
  prevVerb: string | null | undefined,
  nextLabel: string,
): Verb {
  const inferredBefore = inferVerb(prevLabel);
  const inferredAfter = inferVerb(nextLabel);
  return inferredAfter === inferredBefore ? normalizeVerb(prevVerb) : inferredAfter;
}
