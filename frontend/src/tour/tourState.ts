import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

/**
 * Tour mode is a sessionStorage flag storing the current step id. It mirrors the
 * `mira:impersonating` precedent and deliberately never reads or writes
 * `mira:token`/`mira:role`/`mira:username`, so a logged-in student can replay the
 * tour without disturbing their auth state.
 */
const TOUR_KEY = 'mira:tour';
const FIRST_STEP_ID = 'welcome-dashboard';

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

/** Begin the tour at the first step and land on the student dashboard. */
export function startTour(): void {
  setTourStepId(FIRST_STEP_ID);
  navigate('user-home');
}

/** Clear the flag; return a logged-in student home, otherwise to login. */
export function endTour(): void {
  sessionStorage.removeItem(TOUR_KEY);
  navigate(getToken() ? 'user-home' : 'login');
}
