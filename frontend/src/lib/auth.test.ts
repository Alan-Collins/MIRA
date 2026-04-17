import { describe, it, expect, beforeEach } from 'vitest';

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

  it('persists under the key aibil:token', async () => {
    const { setToken } = await import('./auth');
    setToken('tok123');
    expect(localStorage.getItem('aibil:token')).toBe('tok123');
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

  it('persists under the key aibil:role', async () => {
    const { setUserRole } = await import('./auth');
    setUserRole('user');
    expect(localStorage.getItem('aibil:role')).toBe('user');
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

  it('persists under the key aibil:username', async () => {
    const { setUsername } = await import('./auth');
    setUsername('bob');
    expect(localStorage.getItem('aibil:username')).toBe('bob');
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
