const TOKEN_KEY = 'mira:token';
const ROLE_KEY = 'mira:role';
const USERNAME_KEY = 'mira:username';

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

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(ROLE_KEY);
  localStorage.removeItem(USERNAME_KEY);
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
  clearToken();
}
