import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import { TOUR_STEPS, TOUR_FIRST_STEP_ID } from './tour/steps';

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
    window.location.hash = '';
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

    expect(await screen.findByRole('heading', { name: /^home$/i })).toBeInTheDocument();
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
    expect(screen.queryByRole('heading', { name: /^home$/i })).not.toBeInTheDocument();
    expect(localStorage.getItem('mira:token')).toBeNull();
  });
});

describe('App browser history navigation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    localStorage.clear();
    window.location.hash = '';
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
    expect(await screen.findByRole('heading', { name: /^home$/i })).toBeInTheDocument();
  }

  it('seeds the current history entry with the initial route', async () => {
    await renderLoggedIn();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('user-home');
  });

  it('pushes a new history entry when navigating to a new route', async () => {
    await renderLoggedIn();
    const lenBefore = window.history.length;
    dispatchNavigate('help');
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('help');
    expect(window.history.length).toBe(lenBefore + 1);
  });

  it('restores the previous route when the browser Back button is pressed', async () => {
    await renderLoggedIn();
    dispatchNavigate('help');
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();

    act(() => {
      window.history.back();
    });

    expect(await screen.findByRole('heading', { name: /^home$/i })).toBeInTheDocument();
  });

  it('restores forward route state when the browser Forward button is pressed', async () => {
    await renderLoggedIn();
    dispatchNavigate('help');
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();

    act(() => {
      window.history.back();
    });
    expect(await screen.findByRole('heading', { name: /^home$/i })).toBeInTheDocument();

    act(() => {
      window.history.forward();
    });
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();
  });

  it('updates the address-bar hash when navigating', async () => {
    await renderLoggedIn();
    dispatchNavigate('help', { section: 'pair-coding' });
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();
    expect(window.location.hash).toBe('#/help/pair-coding');
  });

  it('normalizes the seeded entry hash on mount', async () => {
    await renderLoggedIn();
    expect(window.location.hash).toBe('#/home');
  });
});

describe('App shell wrapping', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    localStorage.clear();
    window.location.hash = '';
    window.history.replaceState(null, '');
  });

  it('renders the sidebar navigation around in-shell routes', async () => {
    localStorage.setItem('mira:token', 'good-token');
    localStorage.setItem('mira:role', 'user');
    routeFetch(200);
    await renderApp();

    expect(await screen.findByRole('heading', { name: /^home$/i })).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: /main navigation/i })).toBeInTheDocument();
  });

  it('renders full-screen routes without the sidebar', async () => {
    routeFetch(200);
    await renderApp();

    expect(await screen.findByLabelText(/username/i)).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: /main navigation/i })).not.toBeInTheDocument();
  });
});

describe('App hash deep-linking', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    localStorage.clear();
    window.location.hash = '';
    window.history.replaceState(null, '');
  });

  async function renderAt(hash: string, role: 'user' | 'manager' = 'user') {
    window.location.hash = hash;
    localStorage.setItem('mira:token', 'good-token');
    localStorage.setItem('mira:role', role);
    routeFetch(200);
    return renderApp();
  }

  it('opens a reconstructable route from the hash on load', async () => {
    await renderAt('#/help/faq');
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('help');
  });

  it('falls a live-session deep link back to its exercise list', async () => {
    await renderAt('#/pair-coding');
    // No in-memory launch state → lands on the pair-coding exercise list.
    await waitFor(() => {
      expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('exercise-list');
    });
  });

  it('sends a student deep-linking to a manager-only route back home', async () => {
    await renderAt('#/reporting', 'user');
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /^home$/i })).toBeInTheDocument();
    });
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('user-home');
  });

  it('lands an unauthenticated deep link on login, then resumes after login', async () => {
    window.location.hash = '#/help/faq';
    routeFetch(200);
    await renderApp();
    // No token → login view.
    expect(await screen.findByLabelText(/username/i)).toBeInTheDocument();

    // Simulate a successful login navigating to the plain home route.
    localStorage.setItem('mira:role', 'user');
    act(() => {
      window.dispatchEvent(new CustomEvent('mira:navigate', { detail: { route: 'user-home' } }));
    });
    expect(await screen.findByRole('heading', { name: /Help & Guides/i })).toBeInTheDocument();
    expect(window.location.hash).toBe('#/help/faq');
  });
});

describe('App tour mode', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    localStorage.clear();
    sessionStorage.clear();
    window.location.hash = '';
    window.history.replaceState(null, '');
  });

  function dispatchNavigate(route: string, state?: unknown) {
    act(() => {
      window.dispatchEvent(new CustomEvent('mira:navigate', { detail: { route, state } }));
    });
  }

  it('starts the tour from the login page: the welcome modal mounts without leaving login', async () => {
    // Regression: the first step is anchored to 'login', the page the user is
    // already on. Activating the tour must mount the overlay even though the
    // route doesn't change, so the welcome modal appears over the login view.
    routeFetch(200);
    await renderApp();
    expect(await screen.findByRole('button', { name: /take a tour/i })).toBeInTheDocument();

    act(() => {
      screen.getByRole('button', { name: /take a tour/i }).click();
    });

    const dialog = await screen.findByRole('dialog');
    const welcomeStep = TOUR_STEPS.find((s) => s.id === TOUR_FIRST_STEP_ID)!;
    expect(dialog).toHaveTextContent(welcomeStep.modal!.title);
    // Still on login (its form is behind the modal), not bounced elsewhere.
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('login');
  });

  it('remaps a pair-coding navigation to the tour session view while the tour is active', async () => {
    // The tour is at the step whose highlighted action is the pair-coding card,
    // so it resumes on the Practice landing.
    sessionStorage.setItem('mira:tour', JSON.stringify({ stepId: 'goto-pair' }));
    routeFetch(200);
    await renderApp();
    expect(await screen.findByRole('heading', { name: /^practice$/i })).toBeInTheDocument();

    dispatchNavigate('exercise-list', { kind: 'pair_coding' });

    // The remap lands on the real animated pair-coding tour view (its read-only editor mounts).
    expect(await screen.findByRole('textbox', { name: /code/i })).toBeInTheDocument();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('tour-pair-coding');
  });

  it('does not validate a stored token on startup while the tour is active', async () => {
    localStorage.setItem('mira:token', 'good-token');
    localStorage.setItem('mira:role', 'user');
    sessionStorage.setItem('mira:tour', JSON.stringify({ stepId: 'welcome-dashboard' }));
    routeFetch(200);

    await renderApp();

    expect(await screen.findByRole('heading', { name: /^home$/i })).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalledWith('/auth/me', expect.anything());
  });

  it('resumes a mid-tour reload at the stored step’s route, with no token and no validateToken', async () => {
    // A mid-tour reload with no token must land on the stored step's anchor
    // route (here 'practice-intro' → 'practice'), not bounce to login, and must
    // not fire the backend token check (design §7).
    sessionStorage.setItem('mira:tour', JSON.stringify({ stepId: 'practice-intro' }));
    routeFetch(200);

    await renderApp();

    // The practice-intro modal (its title comes from the step table, not pinned
    // here) confirms the tour resumed at this step, over the real Practice landing.
    const practiceIntro = TOUR_STEPS.find((s) => s.id === 'practice-intro')!;
    expect(
      await screen.findByRole('dialog', { name: practiceIntro.modal!.title }),
    ).toBeInTheDocument();
    expect((window.history.state as { miraRoute?: string })?.miraRoute).toBe('practice');
    expect(screen.queryByLabelText(/username/i)).not.toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalledWith('/auth/me', expect.anything());
  });
});
