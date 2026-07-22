import { describe, expect, it } from 'vitest';
import { verbShortLabel, verbFullLabel, syncVerbToLabel } from './verbs';

describe('verbShortLabel', () => {
  it('returns the name portion before the em-dash', () => {
    expect(verbShortLabel('writes_implements')).toBe('writes / implements');
    expect(verbShortLabel('states_defines')).toBe('states / defines');
  });

  it('falls back to literal for undefined/legacy verbs', () => {
    expect(verbShortLabel(undefined)).toBe('literal');
    expect(verbShortLabel('not_a_verb')).toBe('literal');
  });
});

describe('verbFullLabel', () => {
  it('returns the full option label including the definition', () => {
    expect(verbFullLabel('writes_implements')).toBe(
      'writes / implements — authors (or modifies) code',
    );
  });

  it('falls back to the literal definition for undefined verbs', () => {
    expect(verbFullLabel(undefined)).toBe('literal — the label itself carries the bar');
  });
});

describe('syncVerbToLabel', () => {
  it('adopts the new verb when the label\'s leading verb is replaced', () => {
    expect(
      syncVerbToLabel('Predicts the result of append', 'predicts_traces', 'Explains why append mutates'),
    ).toBe('explains_justifies');
  });

  it('re-infers even when the stored verb never matched the old label', () => {
    // Extraction-pipeline and hand-picked verbs often disagree with label inference;
    // the author still expects the select to follow a rewritten main verb.
    expect(
      syncVerbToLabel('Termination of append is stated', 'states_defines', 'Predicts the result of append'),
    ).toBe('predicts_traces');
  });

  it('keeps a deliberate verb when the edit does not change the leading verb', () => {
    expect(
      syncVerbToLabel('Explains why append mutates', 'debugs_corrects', 'Explains why append mutates in place'),
    ).toBe('debugs_corrects');
  });

  it('keeps the verb for edits that leave inference at literal', () => {
    expect(
      syncVerbToLabel('Big-O of append', 'states_defines', 'Big-O of append and pop'),
    ).toBe('states_defines');
  });

  it('infers from scratch as an empty new criterion is typed', () => {
    expect(syncVerbToLabel('', 'literal', 'Writes a list comprehension')).toBe('writes_implements');
  });

  it('normalizes a legacy or missing stored verb when it keeps it', () => {
    expect(syncVerbToLabel('Big-O of append', 'not_a_verb', 'Big-O of append and pop')).toBe('literal');
    expect(syncVerbToLabel('Big-O of append', undefined, 'Big-O of append and pop')).toBe('literal');
  });
});
