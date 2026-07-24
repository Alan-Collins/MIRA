import { describe, it, expect } from 'vitest';
import {
  isCriterionTargeted,
  criterionState,
  objectiveTargetingState,
  targetingClass,
  targetingGlyph,
  targetingShortLabel,
  targetingTitle,
} from './criterionTargeting';

describe('criterionTargeting', () => {
  describe('per-criterion status', () => {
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

    it('maps a criterion to a two-valued state — never partial', () => {
      const untargeted = [{ criterion_uid: 'c2', label: 'Slice' }];
      expect(criterionState(true, untargeted, 'c1')).toBe('targeted');
      expect(criterionState(true, untargeted, 'c2')).toBe('untargeted');
    });
  });

  describe('objective rollup', () => {
    it('is untargeted when no exercise covers the objective', () => {
      expect(objectiveTargetingState(false, [], 3)).toBe('untargeted');
    });

    it('is targeted when a covered objective has no untargeted criteria', () => {
      expect(objectiveTargetingState(true, [], 3)).toBe('targeted');
      expect(objectiveTargetingState(true, undefined, 3)).toBe('targeted');
    });

    it('is partial when a covered objective has some untargeted criteria', () => {
      expect(objectiveTargetingState(true, [{ criterion_uid: 'c2', label: 'S' }], 3)).toBe('partial');
    });

    it('is untargeted when every criterion of a covered objective is untargeted', () => {
      // Defensive: an exercise linked with a stale criterion subset could target
      // nothing that still exists. "Covered" is then misleading.
      const all = [
        { criterion_uid: 'c1', label: 'A' },
        { criterion_uid: 'c2', label: 'B' },
      ];
      expect(objectiveTargetingState(true, all, 2)).toBe('untargeted');
    });

    it('treats an objective with no criteria as targeted when covered', () => {
      expect(objectiveTargetingState(true, [], 0)).toBe('targeted');
    });

    it('is excluded — not untargeted — when the objective is excluded from practice', () => {
      // Nothing is meant to target an excluded objective, so flagging it red as
      // a coverage gap is wrong; it has its own state.
      expect(objectiveTargetingState(false, [], 3, true)).toBe('excluded');
      expect(objectiveTargetingState(true, [], 3, true)).toBe('excluded');
    });

    it('marks the criteria of an excluded objective excluded too', () => {
      expect(criterionState(false, [], 'c1', true)).toBe('excluded');
      expect(criterionState(true, [{ criterion_uid: 'c1', label: 'A' }], 'c1', true)).toBe('excluded');
    });
  });

  describe('presentation', () => {
    it('gives each state a class, an ordinal glyph, and a mouseover title', () => {
      expect(targetingClass('targeted')).toBe('criterion-target criterion-target--targeted');
      expect(targetingClass('partial')).toBe('criterion-target criterion-target--partial');
      expect(targetingClass('untargeted')).toBe('criterion-target criterion-target--untargeted');
      expect(targetingClass('excluded')).toBe('criterion-target criterion-target--excluded');

      // Filled / half / empty reads as an ordinal ramp, so the glyph alone conveys
      // the state under any colour-vision deficiency (WCAG 1.4.1).
      expect(targetingGlyph('targeted')).toBe('●');
      expect(targetingGlyph('partial')).toBe('◐');
      expect(targetingGlyph('untargeted')).toBe('○');
      // Excluded sits off that ramp entirely — it is not a worse "none".
      expect(targetingGlyph('excluded')).toBe('—');

      expect(targetingTitle('targeted')).toBe('targeted by an exercise');
      expect(targetingTitle('untargeted')).toBe('not targeted by any exercises');
      expect(targetingTitle('partial')).toBe(
        'partially targeted — some criteria are not targeted by any exercises',
      );
      expect(targetingTitle('excluded')).toBe(
        'excluded from practice — no exercise needs to target it',
      );
    });

    it('keeps the screen-reader label terse — it lands inside a row accessible name', () => {
      expect(targetingShortLabel('targeted')).toBe('targeted');
      expect(targetingShortLabel('partial')).toBe('partially targeted');
      expect(targetingShortLabel('untargeted')).toBe('not targeted');
      expect(targetingShortLabel('excluded')).toBe('excluded from practice');
    });
  });
});
