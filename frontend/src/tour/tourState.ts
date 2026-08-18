import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { parseHash } from '../lib/routeUrl';
import { TOUR_FIRST_STEP_ID, WHY_MIRA_FIRST_STEP_ID } from './steps';

/**
 * Tour mode is a sessionStorage flag storing the current step id (and the step the
 * tour was entered at, which bounds the Back control). It mirrors the
 * `mira:impersonating` precedent and deliberately never reads or writes
 * `mira:token`/`mira:role`/`mira:username`, so a logged-in student can replay the
 * tour without disturbing their auth state.
 */
const TOUR_KEY = 'mira:tour';

export function isTourActive(): boolean {
  return sessionStorage.getItem(TOUR_KEY) !== null;
}

function readState(): { stepId?: string; startId?: string } {
  const raw = sessionStorage.getItem(TOUR_KEY);
  if (!raw) return {};
  try {
    return JSON.parse(raw) as { stepId?: string; startId?: string };
  } catch {
    return {};
  }
}

export function getTourStepId(): string | null {
  return readState().stepId ?? null;
}

/**
 * The step this visitor's tour began at — `welcome-tour` for "Take a tour",
 * `why-intro` for the Why-MIRA prologue. Back stops here rather than reversing
 * into prologue steps a "Take a tour" visitor deliberately skipped. Null when
 * unknown (no tour, or one resumed from a session that predates this field), in
 * which case Back is bounded only by the start of the step table.
 */
export function getTourStartId(): string | null {
  return readState().startId ?? null;
}

/** Move to a step, preserving the recorded entry step. */
export function setTourStepId(id: string): void {
  sessionStorage.setItem(TOUR_KEY, JSON.stringify({ ...readState(), stepId: id }));
}

/**
 * Begin the tour at the first (floating) step, staying on the page the user is
 * currently on so the welcome modal floats over it. The current route is read
 * from the URL hash (App keeps it in sync); unknown/empty hashes fall back to
 * the student home. Re-navigating to the current route is what mounts the tour
 * overlay (App re-renders on the navigate event even when the route is unchanged).
 */
export function startTour(): void {
  startAt(TOUR_FIRST_STEP_ID);
}

/**
 * Begin the Why-use-MIRA prologue (same floating-start mechanics as
 * `startTour`); its closing modal chains into the main tour.
 */
export function startWhyMira(): void {
  startAt(WHY_MIRA_FIRST_STEP_ID);
}

function startAt(stepId: string): void {
  sessionStorage.setItem(TOUR_KEY, JSON.stringify({ stepId, startId: stepId }));
  const current = parseHash(window.location.hash);
  navigate(current?.route ?? 'user-home', current?.state);
}

/** Clear the flag; return a logged-in student home, otherwise to login. */
export function endTour(): void {
  sessionStorage.removeItem(TOUR_KEY);
  navigate(getToken() ? 'user-home' : 'login');
}
