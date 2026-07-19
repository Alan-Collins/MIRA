import { describe, it, expect } from 'vitest';
import {
  isCriterionTargeted,
  criterionTargetingClass,
  criterionTargetingTitle,
} from './criterionTargeting';

describe('criterionTargeting', () => {
  it('treats every criterion of an uncovered objective as untargeted', () => {
    expect(isCriterionTargeted(false, [], 'c1')).toBe(false);
    expect(isCriterionTargeted(false, undefined, 'c1')).toBe(false);
  });

  it('treats a covered objective with no untargeted list as fully targeted', () => {
    // Backend omits/empties `untargeted_criteria` when an exercise targets the
    // whole objective — every criterion counts as targeted.
    expect(isCriterionTargeted(true, [], 'c1')).toBe(true);
    expect(isCriterionTargeted(true, undefined, 'c1')).toBe(true);
  });

  it('marks only the criteria absent from the untargeted list as targeted', () => {
    const untargeted = [{ criterion_uid: 'c2', label: 'Slice' }];
    expect(isCriterionTargeted(true, untargeted, 'c1')).toBe(true);
    expect(isCriterionTargeted(true, untargeted, 'c2')).toBe(false);
  });

  it('exposes a per-criterion class and mouseover title for each state', () => {
    expect(criterionTargetingClass(true)).toBe('criterion-target criterion-target--targeted');
    expect(criterionTargetingClass(false)).toBe('criterion-target criterion-target--untargeted');
    expect(criterionTargetingTitle(true)).toBe('targeted by an exercise');
    expect(criterionTargetingTitle(false)).toBe('not targeted by any exercises');
  });
});
