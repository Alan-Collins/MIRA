import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function jsonResponse(body: unknown, status = 200): Promise<Response> {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  } as Response);
}

/** Route /auth/me to the given status; everything else returns an empty 200. */
function routeFetch(meStatus: number) {
  mockFetch.mockImplementation((url: string) => {
    if (typeof url === 'string' && url.startsWith('/auth/me')) {
      return meStatus === 200 ? jsonResponse({ username: 'alice' }) : jsonResponse({}, meStatus);
    }
    return jsonResponse({ counts: {} });
  });
}

async function renderApp() {
  vi.resetModules();
  const { default: App } = await import('./App');
  return render(<App />);
}

describe('App startup auth gating', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    localStorage.clear();
  });

  it('renders the login view when no token is stored, without validating', async () => {
    routeFetch(200);
    await renderApp();

    expect(await screen.findByText(/Mentored Interactive Roleplay Assistant/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/username/i)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalledWith('/auth/me', expect.anything());
  });

  it('validates the stored token and shows the home view when it is accepted', async () => {
    localStorage.setItem('mira:token', 'good-token');
    localStorage.setItem('mira:role', 'user');
    routeFetch(200);

    await renderApp();

    expect(await screen.findByText(/Choose a learning tool/i)).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith('/auth/me', {
      headers: { Authorization: 'Bearer good-token' },
    });
  });

  it('redirects to login and clears the token when the stored token is rejected', async () => {
    localStorage.setItem('mira:token', 'stale-token');
    localStorage.setItem('mira:role', 'user');
    routeFetch(401);

    await renderApp();

    await waitFor(() => {
      expect(screen.getByLabelText(/username/i)).toBeInTheDocument();
    });
    expect(screen.queryByText(/Choose a learning tool/i)).not.toBeInTheDocument();
    expect(localStorage.getItem('mira:token')).toBeNull();
  });
});

describe('App browser history navigation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    localStorage.clear();
    window.history.replaceState(null, '');
  });

  function dispatchNavigate(route: string, state?: unknown) {
    act(() => {
      window.dispatchEvent(new CustomEvent('mira:navigate', { detail: { route, state } }));
    });
  }

  async function renderLoggedIn() {
    localStorage.setItem('mira:token', 'good-token');
    localStorage.setItem('mira:role', 'user');
    routeFetch(200);
    await renderApp();
    expect(await screen.findByText(/Choose a learning tool/i)).toBeInTheDocument();
  }

  it('seeds the current history entry with the initial route', async () => {
    await renderLoggedIn();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('user-home');
  });

  it('pushes a new history entry when navigating to a new route', async () => {
    await renderLoggedIn();
    const lenBefore = window.history.length;
    dispatchNavigate('help');
    expect(await screen.findByText(/Help & Guides/i)).toBeInTheDocument();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('help');
    expect(window.history.length).toBe(lenBefore + 1);
  });

  it('restores the previous route when the browser Back button is pressed', async () => {
    await renderLoggedIn();
    dispatchNavigate('help');
    expect(await screen.findByText(/Help & Guides/i)).toBeInTheDocument();

    act(() => {
      window.history.back();
    });

    expect(await screen.findByText(/Choose a learning tool/i)).toBeInTheDocument();
  });

  it('restores forward route state when the browser Forward button is pressed', async () => {
    await renderLoggedIn();
    dispatchNavigate('help');
    expect(await screen.findByText(/Help & Guides/i)).toBeInTheDocument();

    act(() => {
      window.history.back();
    });
    expect(await screen.findByText(/Choose a learning tool/i)).toBeInTheDocument();

    act(() => {
      window.history.forward();
    });
    expect(await screen.findByText(/Help & Guides/i)).toBeInTheDocument();
  });
});
