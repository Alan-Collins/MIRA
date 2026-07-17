import { navigate } from './navigate';
import { isTourActive } from '../tour/tourState';
import { resolveTourFetch } from '../tour/demoData';

const TOKEN_KEY = 'mira:token';
const ROLE_KEY = 'mira:role';
const USERNAME_KEY = 'mira:username';
const AUTH_SOURCE_KEY = 'mira:auth-source';
// Survives clearToken() so the login view can explain an expired/ended LTI session
// even after auth state is wiped. Cleared on the next successful login (either front door).
const LTI_EXPIRED_KEY = 'mira:lti-session-expired';

export type AuthSource = 'lti';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function getUserRole(): 'user' | 'manager' | null {
  return localStorage.getItem(ROLE_KEY) as 'user' | 'manager' | null;
}

export function setUserRole(role: 'user' | 'manager'): void {
  localStorage.setItem(ROLE_KEY, role);
}

export function getUsername(): string | null {
  return localStorage.getItem(USERNAME_KEY);
}

export function setUsername(username: string): void {
  localStorage.setItem(USERNAME_KEY, username);
}

/**
 * How the current session was established. `'lti'` means the user arrived via a
 * Canvas LTI launch and has no password — so a 401/logout must send them back to
 * their Canvas course, not to the (dead-end) password form. Read it *before*
 * `clearToken` runs, since clearing wipes it.
 */
export function getAuthSource(): AuthSource | null {
  return localStorage.getItem(AUTH_SOURCE_KEY) as AuthSource | null;
}

export function setAuthSource(source: AuthSource): void {
  localStorage.setItem(AUTH_SOURCE_KEY, source);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(ROLE_KEY);
  localStorage.removeItem(USERNAME_KEY);
  localStorage.removeItem(AUTH_SOURCE_KEY);
}

/**
 * If the session being torn down was an LTI launch, record that so the login view
 * can tell the (passwordless) user to re-open MIRA from Canvas. Must be called
 * *before* `clearToken`, which wipes the auth-source marker.
 */
export function markLtiExpiredIfNeeded(): void {
  if (getAuthSource() === 'lti') localStorage.setItem(LTI_EXPIRED_KEY, '1');
}

export function ltiSessionExpired(): boolean {
  return localStorage.getItem(LTI_EXPIRED_KEY) === '1';
}

export function clearLtiSessionExpired(): void {
  localStorage.removeItem(LTI_EXPIRED_KEY);
}

export async function logout(): Promise<void> {
  const token = getToken();
  if (token) {
    try {
      await fetch('/auth/logout', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
    } catch {
      // Ignore network errors — clear local state regardless
    }
  }
  // An explicit logout by an LTI user is still a dead end for the password form, so
  // flag it before wiping auth state (mirrors the 401 path).
  markLtiExpiredIfNeeded();
  clearToken();
}

/**
 * Verify the stored token is still accepted by the backend. Called on app
 * startup so a stale/expired token (e.g. after the 2 h JWT TTL elapses) routes
 * the user to login instead of dropping them into a page where every request
 * 401s. A 401 clears the token; a network error keeps it (the backend may just
 * be briefly unreachable — don't force a logout on transient failures).
 */
export async function validateToken(): Promise<boolean> {
  const token = getToken();
  if (!token) return false;
  try {
    const resp = await fetch('/auth/me', {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (resp.status === 401) {
      markLtiExpiredIfNeeded();
      clearToken();
      return false;
    }
    return resp.ok;
  } catch {
    // Backend unreachable — assume the token may still be valid.
    return true;
  }
}

/**
 * Slide the session forward. Exchanges the stored token for a fresh one (resetting
 * the backend's idle window while preserving its absolute cap) so an actively-used
 * session never lapses mid-task. Called by the activity-driven keepalive
 * (`sessionKeepalive.ts`), throttled — not on every request.
 *
 * A 401 means the idle window already lapsed or the absolute cap was hit: clear
 * auth state and route to login, mirroring `authedFetch`. A network error is
 * transient — keep the token and let the next activity retry.
 */
export async function refreshSession(): Promise<boolean> {
  const token = getToken();
  if (!token) return false;
  try {
    const resp = await fetch('/auth/refresh', {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
    if (resp.status === 401) {
      markLtiExpiredIfNeeded();
      clearToken();
      navigate('login');
      return false;
    }
    if (!resp.ok) return false;
    const data = (await resp.json()) as { token?: string };
    if (data.token) setToken(data.token);
    return true;
  } catch {
    return false;
  }
}

/**
 * `fetch` wrapper for authenticated REST calls. Attaches the bearer token and
 * centralizes 401 handling: a rejected token clears local auth state and routes
 * to login (mirroring `openWebSocket` in `hooks/useWebSocket.ts`). The response
 * is still returned so callers can branch on other statuses.
 */
export async function authedFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
): Promise<Response> {
  // During the tour, short-circuit to canned demo data before any network call
  // so an unauthenticated walkthrough makes zero backend requests (design §7).
  if (isTourActive()) return resolveTourFetch(input);
  const token = getToken();
  const headers = new Headers(init.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const resp = await fetch(input, { ...init, headers });
  if (resp.status === 401) {
    markLtiExpiredIfNeeded();
    clearToken();
    navigate('login');
  }
  return resp;
}
