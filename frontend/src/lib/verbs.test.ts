import { describe, expect, it } from 'vitest';
import { verbShortLabel, verbFullLabel } from './verbs';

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
