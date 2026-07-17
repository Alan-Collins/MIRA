import { describe, it, expect, beforeEach, vi } from 'vitest';

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('getToken / setToken / clearToken', () => {
  it('returns null when no token stored', async () => {
    const { getToken } = await import('./auth');
    expect(getToken()).toBeNull();
  });

  it('returns stored token after setToken', async () => {
    const { getToken, setToken } = await import('./auth');
    setToken('my-jwt');
    expect(getToken()).toBe('my-jwt');
  });

  it('returns null after clearToken', async () => {
    const { getToken, setToken, clearToken } = await import('./auth');
    setToken('my-jwt');
    clearToken();
    expect(getToken()).toBeNull();
  });

  it('persists under the key mira:token', async () => {
    const { setToken } = await import('./auth');
    setToken('tok123');
    expect(localStorage.getItem('mira:token')).toBe('tok123');
  });
});

describe('getUserRole / setUserRole', () => {
  it('returns null when no role stored', async () => {
    const { getUserRole } = await import('./auth');
    expect(getUserRole()).toBeNull();
  });

  it('returns stored role after setUserRole', async () => {
    const { getUserRole, setUserRole } = await import('./auth');
    setUserRole('manager');
    expect(getUserRole()).toBe('manager');
  });

  it('persists under the key mira:role', async () => {
    const { setUserRole } = await import('./auth');
    setUserRole('user');
    expect(localStorage.getItem('mira:role')).toBe('user');
  });
});

describe('getUsername / setUsername', () => {
  it('returns null when no username stored', async () => {
    const { getUsername } = await import('./auth');
    expect(getUsername()).toBeNull();
  });

  it('returns stored username after setUsername', async () => {
    const { getUsername, setUsername } = await import('./auth');
    setUsername('alice');
    expect(getUsername()).toBe('alice');
  });

  it('persists under the key mira:username', async () => {
    const { setUsername } = await import('./auth');
    setUsername('bob');
    expect(localStorage.getItem('mira:username')).toBe('bob');
  });
});

describe('clearToken clears all auth state', () => {
  it('clears token, role, and username', async () => {
    const { setToken, setUserRole, setUsername, clearToken, getToken, getUserRole, getUsername } = await import('./auth');
    setToken('t');
    setUserRole('user');
    setUsername('alice');
    clearToken();
    expect(getToken()).toBeNull();
    expect(getUserRole()).toBeNull();
    expect(getUsername()).toBeNull();
  });
});

describe('logout', () => {
  it('calls POST /auth/logout with the stored token then clears auth state', async () => {
    const { setToken, setUserRole, setUsername, logout, getToken } = await import('./auth');
    setToken('my-token');
    setUserRole('user');
    setUsername('alice');

    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal('fetch', fetchMock);

    await logout();

    expect(fetchMock).toHaveBeenCalledWith('/auth/logout', {
      method: 'POST',
      headers: { Authorization: 'Bearer my-token' },
    });
    expect(getToken()).toBeNull();

    vi.unstubAllGlobals();
  });

  it('clears auth state even if fetch throws', async () => {
    const { setToken, logout, getToken } = await import('./auth');
    setToken('bad-token');

    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network error')));

    await logout();

    expect(getToken()).toBeNull();

    vi.unstubAllGlobals();
  });

  it('clears auth state without calling fetch when no token is stored', async () => {
    const { logout, getToken } = await import('./auth');
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    await logout();

    expect(fetchMock).not.toHaveBeenCalled();
    expect(getToken()).toBeNull();

    vi.unstubAllGlobals();
  });
});

describe('LTI auth-source + expired-session marker', () => {
  it('clearToken also wipes the auth-source marker', async () => {
    const { setAuthSource, getAuthSource, clearToken } = await import('./auth');
    setAuthSource('lti');
    expect(getAuthSource()).toBe('lti');
    clearToken();
    expect(getAuthSource()).toBeNull();
  });

  it('markLtiExpiredIfNeeded records expiry only for an LTI session', async () => {
    const { setAuthSource, markLtiExpiredIfNeeded, ltiSessionExpired } = await import('./auth');
    // No auth source: nothing recorded.
    markLtiExpiredIfNeeded();
    expect(ltiSessionExpired()).toBe(false);
    // LTI source: recorded.
    setAuthSource('lti');
    markLtiExpiredIfNeeded();
    expect(ltiSessionExpired()).toBe(true);
  });

  it('the expired flag survives clearToken (so login can explain it)', async () => {
    const { setAuthSource, markLtiExpiredIfNeeded, clearToken, ltiSessionExpired } =
      await import('./auth');
    setAuthSource('lti');
    markLtiExpiredIfNeeded();
    clearToken();
    expect(ltiSessionExpired()).toBe(true);
  });

  it('a 401 from authedFetch records the LTI expiry before clearing', async () => {
    const { setToken, setAuthSource, authedFetch, ltiSessionExpired } = await import('./auth');
    setToken('stale');
    setAuthSource('lti');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401 }));

    await authedFetch('/exercises/counts');

    expect(ltiSessionExpired()).toBe(true);
    vi.unstubAllGlobals();
  });

  it('logout by an LTI user records the expiry', async () => {
    const { setToken, setAuthSource, logout, ltiSessionExpired } = await import('./auth');
    setToken('tok');
    setAuthSource('lti');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true }));

    await logout();

    expect(ltiSessionExpired()).toBe(true);
    vi.unstubAllGlobals();
  });
});

describe('validateToken', () => {
  it('returns false without calling fetch when no token is stored', async () => {
    const { validateToken } = await import('./auth');
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    expect(await validateToken()).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();

    vi.unstubAllGlobals();
  });

  it('returns true and keeps the token when /auth/me succeeds', async () => {
    const { setToken, validateToken, getToken } = await import('./auth');
    setToken('good-token');
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal('fetch', fetchMock);

    expect(await validateToken()).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith('/auth/me', {
      headers: { Authorization: 'Bearer good-token' },
    });
    expect(getToken()).toBe('good-token');

    vi.unstubAllGlobals();
  });

  it('returns false and clears the token when /auth/me returns 401', async () => {
    const { setToken, setUserRole, validateToken, getToken } = await import('./auth');
    setToken('stale-token');
    setUserRole('user');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401 }));

    expect(await validateToken()).toBe(false);
    expect(getToken()).toBeNull();

    vi.unstubAllGlobals();
  });

  it('returns true and keeps the token on network error (backend unreachable)', async () => {
    const { setToken, validateToken, getToken } = await import('./auth');
    setToken('maybe-good');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network error')));

    expect(await validateToken()).toBe(true);
    expect(getToken()).toBe('maybe-good');

    vi.unstubAllGlobals();
  });
});

describe('refreshSession', () => {
  it('returns false without calling fetch when no token is stored', async () => {
    const { refreshSession } = await import('./auth');
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    expect(await refreshSession()).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();

    vi.unstubAllGlobals();
  });

  it('stores the new token and returns true on success', async () => {
    const { setToken, refreshSession, getToken } = await import('./auth');
    setToken('old');
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ token: 'fresh', role: 'manager' }) }),
    );

    expect(await refreshSession()).toBe(true);
    expect(getToken()).toBe('fresh');

    vi.unstubAllGlobals();
  });

  it('clears the token and redirects to login on 401', async () => {
    const { setToken, refreshSession, getToken } = await import('./auth');
    setToken('stale');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401 }));
    const onNavigate = vi.fn();
    window.addEventListener('mira:navigate', onNavigate);

    expect(await refreshSession()).toBe(false);
    expect(getToken()).toBeNull();
    expect(onNavigate).toHaveBeenCalledTimes(1);
    expect((onNavigate.mock.calls[0][0] as CustomEvent).detail).toEqual({
      route: 'login',
      state: undefined,
    });

    window.removeEventListener('mira:navigate', onNavigate);
    vi.unstubAllGlobals();
  });

  it('keeps the token and returns false on a network error', async () => {
    const { setToken, refreshSession, getToken } = await import('./auth');
    setToken('keep');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));

    expect(await refreshSession()).toBe(false);
    expect(getToken()).toBe('keep');

    vi.unstubAllGlobals();
  });
});

describe('authedFetch', () => {
  it('attaches the Authorization header from the stored token', async () => {
    const { setToken, authedFetch } = await import('./auth');
    setToken('tok');
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal('fetch', fetchMock);

    await authedFetch('/exercises/counts');

    const [, init] = fetchMock.mock.calls[0];
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer tok');

    vi.unstubAllGlobals();
  });

  it('preserves caller-supplied headers and init options', async () => {
    const { setToken, authedFetch } = await import('./auth');
    setToken('tok');
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal('fetch', fetchMock);

    await authedFetch('/conversations/abc', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });

    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe('PATCH');
    expect(init.body).toBe('{}');
    const headers = new Headers(init.headers);
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(headers.get('Authorization')).toBe('Bearer tok');

    vi.unstubAllGlobals();
  });

  it('returns the response and does not redirect on success', async () => {
    const { setToken, authedFetch } = await import('./auth');
    setToken('tok');
    const resp = { ok: true, status: 200 };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(resp));
    const onNavigate = vi.fn();
    window.addEventListener('mira:navigate', onNavigate);

    const result = await authedFetch('/exercises/counts');

    expect(result).toBe(resp);
    expect(onNavigate).not.toHaveBeenCalled();

    window.removeEventListener('mira:navigate', onNavigate);
    vi.unstubAllGlobals();
  });

  it('clears the token and redirects to login on a 401 response', async () => {
    const { setToken, authedFetch, getToken } = await import('./auth');
    setToken('stale');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401 }));
    const onNavigate = vi.fn();
    window.addEventListener('mira:navigate', onNavigate);

    await authedFetch('/exercises/counts');

    expect(getToken()).toBeNull();
    expect(onNavigate).toHaveBeenCalledTimes(1);
    expect((onNavigate.mock.calls[0][0] as CustomEvent).detail).toEqual({
      route: 'login',
      state: undefined,
    });

    window.removeEventListener('mira:navigate', onNavigate);
    vi.unstubAllGlobals();
  });
});

describe('authedFetch during the tour', () => {
  function startTour() {
    sessionStorage.setItem('mira:tour', JSON.stringify({ stepId: 'welcome-dashboard' }));
  }

  it('short-circuits to canned demo data without hitting the network', async () => {
    startTour();
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const { authedFetch } = await import('./auth');
    const { TOUR_STATS } = await import('../tour/demoData');

    const resp = await authedFetch('/me/stats');

    expect(fetchMock).not.toHaveBeenCalled();
    expect(resp.status).toBe(200);
    await expect(resp.json()).resolves.toEqual(TOUR_STATS);

    vi.unstubAllGlobals();
  });

  it('returns a synthetic 404 for an unmapped path without hitting the network', async () => {
    startTour();
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const { authedFetch } = await import('./auth');

    const resp = await authedFetch('/me/objectives/7/optout', { method: 'POST' });

    expect(fetchMock).not.toHaveBeenCalled();
    expect(resp.status).toBe(404);

    vi.unstubAllGlobals();
  });

  it('calls the network as usual when the tour is not active', async () => {
    const { setToken, authedFetch } = await import('./auth');
    setToken('tok');
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal('fetch', fetchMock);

    await authedFetch('/me/stats');

    expect(fetchMock).toHaveBeenCalledTimes(1);

    vi.unstubAllGlobals();
  });
});
