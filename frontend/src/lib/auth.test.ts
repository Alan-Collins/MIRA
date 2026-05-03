import { describe, it, expect, beforeEach, vi } from 'vitest';

beforeEach(() => {
  localStorage.clear();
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
