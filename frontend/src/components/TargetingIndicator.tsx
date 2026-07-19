import type { ReactNode } from 'react';
import {
  targetingClass,
  targetingGlyph,
  targetingShortLabel,
  targetingTitle,
  type TargetingState,
} from '../lib/criterionTargeting';

// Wraps a label with its exercise-targeting state. The glyph is the primary
// channel (ordinal: filled/half/empty) and colour reinforces it — see the
// accessibility note in `lib/criterionTargeting`. The glyph is aria-hidden and
// the state is exposed to assistive tech through the title instead, so screen
// readers read "Append to a list, targeted by an exercise" rather than a bullet.

type Props = { state: TargetingState; children: ReactNode };

export function TargetingIndicator({ state, children }: Props) {
  return (
    <span
      className={targetingClass(state)}
      data-targeting={state}
      title={targetingTitle(state)}
    >
      <span className="criterion-target__glyph" aria-hidden="true">
        {targetingGlyph(state)}
      </span>
      <span className="criterion-target__label">{children}</span>
      <span className="visually-hidden">{` (${targetingShortLabel(state)})`}</span>
    </span>
  );
}
