import { describe, it, expect } from 'vitest';
import { cardClass } from './exerciseCounts';

describe('cardClass', () => {
  it('returns card--disabled when the kind has zero available exercises', () => {
    expect(cardClass({ ta_office_hours: 0 }, 'ta_office_hours')).toBe('card card--disabled');
  });

  it('returns card--active when the kind has one or more available exercises', () => {
    expect(cardClass({ ta_office_hours: 3 }, 'ta_office_hours')).toBe('card card--active');
  });

  it('treats a missing kind as zero (disabled)', () => {
    expect(cardClass({}, 'pair_coding')).toBe('card card--disabled');
  });
});
