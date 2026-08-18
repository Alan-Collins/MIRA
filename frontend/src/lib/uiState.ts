// Small per-user UI flags, stored server-side (`/me/ui-state`) rather than in
// localStorage. The first consumer is the per-exercise-kind intro window, which
// must appear on a student's *first* session of a kind and never again — a
// per-browser flag re-nags on a lab machine or a second device, and a manager
// could not reset it.

import { authedFetch } from './auth';
import type { ExerciseKind } from './exerciseCounts';

/** Flag key for "this student has met the intro for <kind>". */
export function kindIntroKey(kind: ExerciseKind): string {
  return `kind-intro:${kind}`;
}

/**
 * Flag key for "this student has met the About window for exercise <id>".
 * Keyed by exercise rather than by kind: the description is the brief for this
 * one exercise, so meeting it once says nothing about the next.
 */
export function exerciseAboutKey(exerciseId: number): string {
  return `exercise-about:${exerciseId}`;
}

/** The whole flag map for the current user. Rejects on a failed request. */
export async function fetchUiState(): Promise<Record<string, string>> {
  const resp = await authedFetch('/me/ui-state');
  if (!resp.ok) throw new Error(`ui-state ${resp.status}`);
  const data: { state?: Record<string, string> } = await resp.json();
  return data.state ?? {};
}

/**
 * Set a flag. Deliberately swallows failures: the caller has already shown the
 * thing this records, so there is nothing useful to say to the student, and a
 * throw here would surface as an unhandled rejection mid-session.
 */
export async function setUiFlag(key: string, value = 'seen'): Promise<void> {
  try {
    await authedFetch(`/me/ui-state/${encodeURIComponent(key)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value }),
    });
  } catch {
    // Ignored on purpose — see above.
  }
}
