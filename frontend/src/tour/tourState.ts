import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { parseHash } from '../lib/routeUrl';

/**
 * Tour mode is a sessionStorage flag storing the current step id. It mirrors the
 * `mira:impersonating` precedent and deliberately never reads or writes
 * `mira:token`/`mira:role`/`mira:username`, so a logged-in student can replay the
 * tour without disturbing their auth state.
 */
const TOUR_KEY = 'mira:tour';
const FIRST_STEP_ID = 'welcome-tour';

export function isTourActive(): boolean {
  return sessionStorage.getItem(TOUR_KEY) !== null;
}

export function getTourStepId(): string | null {
  const raw = sessionStorage.getItem(TOUR_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as { stepId?: string };
    return parsed.stepId ?? null;
  } catch {
    return null;
  }
}

export function setTourStepId(id: string): void {
  sessionStorage.setItem(TOUR_KEY, JSON.stringify({ stepId: id }));
}

/**
 * Begin the tour at the first (floating) step, staying on the page the user is
 * currently on so the welcome modal floats over it. The current route is read
 * from the URL hash (App keeps it in sync); unknown/empty hashes fall back to
 * the student home. Re-navigating to the current route is what mounts the tour
 * overlay (App re-renders on the navigate event even when the route is unchanged).
 */
export function startTour(): void {
  setTourStepId(FIRST_STEP_ID);
  const current = parseHash(window.location.hash);
  navigate(current?.route ?? 'user-home', current?.state);
}

/** Clear the flag; return a logged-in student home, otherwise to login. */
export function endTour(): void {
  sessionStorage.removeItem(TOUR_KEY);
  navigate(getToken() ? 'user-home' : 'login');
}
