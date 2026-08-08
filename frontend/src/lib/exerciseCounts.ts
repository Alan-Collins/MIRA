import { useEffect, useState } from 'react';
import { authedFetch } from './auth';

export type ExerciseKind = 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run' | 'ai_assisted_dev';

// Default to 1 for every kind during loading so exercise-type cards don't flash
// grey before /exercises/counts resolves.
const DEFAULT_COUNTS: Record<string, number> = {
  ta_office_hours: 1,
  pair_coding: 1,
  broken_code: 1,
  predict_run: 1,
  ai_assisted_dev: 1,
};

/**
 * Fetch per-kind available-exercise counts once on mount. Returns the default
 * (all 1) while loading and on error, so cards stay clickable rather than
 * flashing disabled.
 */
export function useExerciseCounts(): Record<string, number> {
  const [counts, setCounts] = useState<Record<string, number>>(DEFAULT_COUNTS);

  useEffect(() => {
    authedFetch('/exercises/counts')
      .then((r) => r.json())
      .then((data: { counts: Record<string, number> }) => setCounts(data.counts ?? {}))
      .catch(() => {
        // Leave defaults (treat as if counts=1, don't grey out) on error.
      });
  }, []);

  return counts;
}

/**
 * Card class for an exercise-kind card: greyed (`card--disabled`) when no
 * exercises of that kind are available, otherwise `card--active`.
 */
export function cardClass(counts: Record<string, number>, kind: string): string {
  const total = counts[kind] ?? 0;
  return total === 0 ? 'card card--disabled' : 'card card--active';
}
