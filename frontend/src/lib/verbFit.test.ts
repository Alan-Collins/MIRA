import { describe, expect, it } from 'vitest';
import { criterionKindFit, verbFitWarnings } from './verbFit';

const objectives = [
  {
    slug: 'loops',
    criteria: [
      { criterion_uid: 'c-write', verb: 'writes_implements' },
      { criterion_uid: 'c-explain', verb: 'explains_justifies' },
      { criterion_uid: 'c-debug', verb: 'debugs_corrects' },
      { criterion_uid: 'c-predict', verb: 'predicts_traces' },
    ],
  },
];

const allRefs = [{ objective_slug: 'loops', criterion_uids: [] as string[] }];

describe('verbFitWarnings', () => {
  it('warns when navigator pair coding targets a writes criterion', () => {
    const w = verbFitWarnings('pair_coding', 'navigator', allRefs, objectives);
    expect(w.some((m) => m.includes('navigator'))).toBe(true);
  });

  it('does not warn for driver pair coding on writes', () => {
    expect(verbFitWarnings('pair_coding', 'driver', allRefs, objectives)).toEqual([]);
  });

  it('warns when predict-and-run targets writes/debugs criteria', () => {
    const w = verbFitWarnings('predict_run', null, allRefs, objectives);
    expect(w.some((m) => m.includes('read-only'))).toBe(true);
  });

  it('warns that broken code only ever edits code already written', () => {
    const w = verbFitWarnings('broken_code', null, allRefs, objectives);
    expect(w.some((m) => m.includes('already written'))).toBe(true);
  });

  it('warns when ta_office_hours targets writes/debugs criteria', () => {
    const w = verbFitWarnings('ta_office_hours', null, allRefs, objectives);
    expect(w.some((m) => m.includes('author or fix code'))).toBe(true);
  });

  it('advises on predicts/traces in ta_office_hours', () => {
    const w = verbFitWarnings('ta_office_hours', null, allRefs, objectives);
    expect(w.some((m) => m.includes('commits a prediction'))).toBe(true);
  });

  it('respects criterion subset selection', () => {
    const refs = [{ objective_slug: 'loops', criterion_uids: ['c-explain'] }];
    // Only the explains criterion is targeted → no writes/debugs/predicts warnings.
    expect(verbFitWarnings('ta_office_hours', null, refs, objectives)).toEqual([]);
  });

  it('defaults a missing verb to literal (no misfit)', () => {
    const objs = [{ slug: 'x', criteria: [{ criterion_uid: 'c1' }] }];
    expect(verbFitWarnings('ta_office_hours', null, [{ objective_slug: 'x', criterion_uids: [] }], objs)).toEqual([]);
  });
});

describe('criterionKindFit', () => {
  it('blocks an authoring verb in a talk-only TA session', () => {
    expect(criterionKindFit('ta_office_hours', null, 'writes_implements')?.severity).toBe('blocking');
    expect(criterionKindFit('ta_office_hours', null, 'debugs_corrects')?.severity).toBe('blocking');
  });

  it('flags predicts/traces in a TA session as advisory, not blocking', () => {
    expect(criterionKindFit('ta_office_hours', null, 'predicts_traces')?.severity).toBe('advisory');
  });

  it('blocks a writes criterion in navigator mode but not driver mode', () => {
    expect(criterionKindFit('pair_coding', 'navigator', 'writes_implements')?.severity).toBe('blocking');
    expect(criterionKindFit('pair_coding', 'driver', 'writes_implements')).toBeNull();
  });

  it('does not judge pair coding until a mode is known', () => {
    expect(criterionKindFit('pair_coding', null, 'writes_implements')).toBeNull();
  });

  it('blocks an authoring verb in read-only predict-and-run', () => {
    expect(criterionKindFit('predict_run', null, 'writes_implements')?.severity).toBe('blocking');
    expect(criterionKindFit('predict_run', null, 'debugs_corrects')?.severity).toBe('blocking');
  });

  it('leaves predict-and-run’s own verbs alone', () => {
    expect(criterionKindFit('predict_run', null, 'predicts_traces')).toBeNull();
    expect(criterionKindFit('predict_run', null, 'interprets')).toBeNull();
  });

  // A broken-code student edits code that is already written: real authoring, but
  // repair rather than composition.
  it('flags a writes criterion in broken code as advisory, not blocking', () => {
    expect(criterionKindFit('broken_code', null, 'writes_implements')?.severity).toBe('advisory');
    expect(criterionKindFit('broken_code', null, 'debugs_corrects')).toBeNull();
  });

  // Deliberate: the student authors probe scripts, and directs the repair of a tool
  // they cannot read. Neither authoring verb is ruled out.
  it('leaves ai_assisted_dev unruled for both authoring verbs', () => {
    expect(criterionKindFit('ai_assisted_dev', 'cli', 'writes_implements')).toBeNull();
    expect(criterionKindFit('ai_assisted_dev', 'cli', 'debugs_corrects')).toBeNull();
  });

  it('reports no misfit for kinds with no rules', () => {
    expect(criterionKindFit('broken_code', null, 'states_defines')).toBeNull();
    expect(criterionKindFit('pair_coding', 'driver', 'debugs_corrects')).toBeNull();
  });

  it('treats a missing verb as literal, which never misfits', () => {
    expect(criterionKindFit('ta_office_hours', null, null)).toBeNull();
    expect(criterionKindFit('ta_office_hours', null, 'nonsense')).toBeNull();
  });

  it('explains the misfit in the message', () => {
    expect(criterionKindFit('ta_office_hours', null, 'writes_implements')?.message)
      .toContain('talk-only');
  });
});
