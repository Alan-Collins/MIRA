import { useEffect, useRef, useState } from 'react';
import {
  setToken,
  setUserRole,
  setUsername,
  setAuthSource,
  clearLtiSessionExpired,
} from '../lib/auth';
import { navigate } from '../lib/navigate';

type Status = 'resolving' | 'error';

/**
 * Landing route for a Canvas LTI launch. The backend `/lti/launch` verifies the
 * launch and 302-redirects the browser here with a one-time ticket in the hash
 * query (`#/lti-launch?ticket=…`). This view exchanges that ticket for the real
 * MIRA session and drops the user on their home — all inside the Canvas iframe,
 * with no password step.
 *
 * Security/UX notes:
 * - The ticket is stripped from the URL (`history.replaceState`) the instant it's
 *   read, so it never lingers in the address bar or browser history.
 * - The exchange is a plain (unauthenticated) fetch — we have no token yet, and
 *   `authedFetch`'s 401 handling would bounce us to login mid-resolve.
 * - An LTI session is passwordless, so on failure we tell the user to re-open MIRA
 *   from Canvas rather than offering the (dead-end) password form.
 */
export function LtiLaunchView() {
  const [status, setStatus] = useState<Status>('resolving');
  // The ticket is single-use; guard against a double exchange (e.g. StrictMode's
  // double-invoked effect), which would consume the ticket and fail the retry.
  const startedRef = useRef(false);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;

    const hash = window.location.hash;
    const qIndex = hash.indexOf('?');
    const params = new URLSearchParams(qIndex >= 0 ? hash.slice(qIndex + 1) : '');
    const ticket = params.get('ticket');

    // Strip the ticket from the URL immediately so it never lingers in history.
    window.history.replaceState(
      { miraRoute: 'lti-launch', miraState: null },
      '',
      '#/lti-launch',
    );

    if (!ticket) {
      setStatus('error');
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        const resp = await fetch('/lti/exchange', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ticket }),
        });
        if (!resp.ok) {
          if (!cancelled) setStatus('error');
          return;
        }
        const data = (await resp.json()) as {
          token: string;
          role: 'user' | 'manager';
          username: string;
        };
        if (cancelled) return;
        setToken(data.token);
        setUserRole(data.role);
        setUsername(data.username);
        setAuthSource('lti');
        clearLtiSessionExpired();
        navigate(data.role === 'manager' ? 'manager-home' : 'user-home');
      } catch {
        if (!cancelled) setStatus('error');
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  if (status === 'error') {
    return (
      <div className="lti-launch-view">
        <div className="lti-launch-card" role="alert">
          <div className="lti-launch-logo">MIRA</div>
          <h1 className="lti-launch-title">Couldn't sign you in</h1>
          <p className="lti-launch-message">
            This launch link has expired or was already used. Please re-open MIRA
            from your Canvas course to start a new session.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="lti-launch-view">
      <div className="lti-launch-card">
        <div className="lti-launch-logo">MIRA</div>
        <p className="lti-launch-message">Signing you in…</p>
      </div>
    </div>
  );
}
