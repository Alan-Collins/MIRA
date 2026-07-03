import { describe, expect, it } from 'vitest';
import { verbFitWarnings } from './verbFit';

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
