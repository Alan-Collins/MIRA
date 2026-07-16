import { useState } from 'react';
import {
  setToken,
  setUserRole,
  setUsername,
  ltiSessionExpired,
  clearLtiSessionExpired,
} from '../lib/auth';
import { navigate } from '../lib/navigate';
import { startTour, startWhyMira } from '../tour/tourState';

export function LoginView() {
  const [username, setUsernameInput] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  // A prior LTI (passwordless) session expired or was logged out. The password form
  // is a dead end for those users, so surface a "re-open from Canvas" notice. Read
  // once at mount; it's cleared when any login succeeds.
  const [ltiExpired] = useState(ltiSessionExpired);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const resp = await fetch('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      if (!resp.ok) {
        if (resp.status === 429) {
          const retryAfter = resp.headers?.get('Retry-After');
          setError(
            retryAfter
              ? `Too many attempts — try again in ${retryAfter} s`
              : 'Too many attempts — try again later'
          );
        } else {
          setError('Invalid credentials');
        }
        return;
      }
      const data = await resp.json() as { token: string; role: 'user' | 'manager' };
      setToken(data.token);
      setUserRole(data.role);
      setUsername(username);
      clearLtiSessionExpired();
      navigate(data.role === 'manager' ? 'manager-home' : 'user-home');
    } catch {
      setError('Network error');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-view">
      <div className="login-card">
        <div className="login-header">
          <div className="login-logo">MIRA</div>
          <div className="login-tagline">Mentored Interactive Roleplay Assistant</div>
        </div>
        {ltiExpired && (
          <p className="login-lti-expired" role="status">
            Your session expired — re-open MIRA from your Canvas course to continue.
          </p>
        )}
        <form className="login-body" onSubmit={handleSubmit}>
          <div className="login-field">
            <label htmlFor="username">Username</label>
            <input
              id="username"
              type="text"
              value={username}
              onChange={(e) => setUsernameInput(e.target.value)}
              autoComplete="username"
              placeholder="Enter username"
            />
          </div>
          <div className="login-field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              placeholder="Enter password"
            />
          </div>
          {error && <p className="login-error" role="alert">{error}</p>}
          <button className="login-submit" type="submit" disabled={loading}>
            {loading ? 'Logging in…' : 'Log in'}
          </button>
        </form>
      </div>
      <div className="login-actions">
        <button className="btn-secondary login-tour" onClick={() => startWhyMira()}>
          Why use MIRA?
        </button>
        <button className="btn-secondary login-tour" onClick={() => startTour()}>
          Take a tour
        </button>
      </div>
    </div>
  );
}
