import { getToken } from './auth';
import { launchExercise, type LaunchableExercise } from './launchExercise';

/**
 * Internal exercise-launch links the mentor emits in chat, e.g.
 * `[Fix the loop bounds](#/exercise/123)`. The chat panel intercepts a click on
 * one of these and launches the exercise directly (same as clicking its card),
 * instead of following the href as a page anchor.
 *
 * Only a bare positive integer id is accepted; anything else (external links,
 * other in-page anchors) parses to null and is left to behave normally.
 */
export function parseExerciseLinkHref(href: string): number | null {
  const match = /^#\/exercise\/(\d+)$/.exec(href.trim());
  if (!match) return null;
  const id = Number(match[1]);
  if (!Number.isInteger(id) || id <= 0) return null;
  return id;
}

/**
 * Resolve a bare exercise id (from a chat link) to its full student-facing
 * record and launch it. Returns false when the exercise can't be found or the
 * student isn't authorized to launch it (the backend answers 404 in both cases).
 */
export async function launchExerciseFromLink(exerciseId: number): Promise<boolean> {
  const token = getToken();
  if (!token) return false;
  const resp = await fetch(`/exercises/${exerciseId}/student-view`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) return false;
  const exercise = (await resp.json()) as LaunchableExercise;
  await launchExercise(exercise);
  return true;
}
