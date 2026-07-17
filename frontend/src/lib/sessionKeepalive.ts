import { getToken, refreshSession } from './auth';
import { isTourActive } from '../tour/tourState';

// Keeps an *actively-used* session alive. On user activity (throttled) it slides
// the backend session forward via POST /auth/refresh, so a manager mid-way through
// a long authoring session is never silently logged out. Going genuinely idle
// stops the refreshes, letting the backend's idle window lapse as intended.

const ACTIVITY_EVENTS = ['click', 'keydown', 'mousemove', 'scroll', 'touchstart'] as const;

// Refresh at most this often, even under continuous activity. Comfortably inside
// the backend's 60-min idle window so an active session's token never expires,
// while keeping the number of refresh requests small.
const MIN_REFRESH_INTERVAL_MS = 5 * 60 * 1000;

let lastRefresh = 0;
let listening = false;

function onActivity(): void {
  // During the guided tour there is no real session to keep alive.
  if (isTourActive() || !getToken()) return;
  const now = Date.now();
  if (now - lastRefresh < MIN_REFRESH_INTERVAL_MS) return;
  lastRefresh = now;
  void refreshSession();
}

/** Begin watching for activity and sliding the session forward. Idempotent. */
export function startSessionKeepalive(): void {
  if (listening) return;
  listening = true;
  // The token is fresh at startup (just logged in / validated), so don't refresh
  // until at least one interval of activity has passed.
  lastRefresh = Date.now();
  for (const ev of ACTIVITY_EVENTS) {
    window.addEventListener(ev, onActivity, { passive: true });
  }
}

/** Stop watching for activity. Idempotent. */
export function stopSessionKeepalive(): void {
  if (!listening) return;
  listening = false;
  for (const ev of ACTIVITY_EVENTS) {
    window.removeEventListener(ev, onActivity);
  }
}
