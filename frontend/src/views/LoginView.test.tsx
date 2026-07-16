import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

// Mock navigation — LoginView calls this to redirect after login
const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

// Mock the tour entry points — "Take a tour" calls startTour(), "Why use
// MIRA?" calls startWhyMira()
const mockStartTour = vi.fn();
const mockStartWhyMira = vi.fn();
vi.mock('../tour/tourState', () => ({
  startTour: () => mockStartTour(),
  startWhyMira: () => mockStartWhyMira(),
}));

// Mock fetch so we control login responses
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeLoginResponse(ok: boolean, body: object, status = 200) {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve(body),
  } as Response);
}

async function renderLoginView() {
  vi.resetModules();
  const { LoginView } = await import('./LoginView');
  return render(<LoginView />);
}

describe('LoginView — rendering', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockStartTour.mockReset();
    mockStartWhyMira.mockReset();
    localStorage.clear();
  });

  it('renders username and password inputs', async () => {
    await renderLoginView();
    expect(screen.getByLabelText(/username/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument();
  });

  it('renders a submit button', async () => {
    await renderLoginView();
    expect(screen.getByRole('button', { name: /log in/i })).toBeInTheDocument();
  });

  it('renders a "Take a tour" button that starts the tour', async () => {
    const user = userEvent.setup();
    await renderLoginView();
    const tourBtn = screen.getByRole('button', { name: /take a tour/i });
    expect(tourBtn).toBeInTheDocument();
    await user.click(tourBtn);
    expect(mockStartTour).toHaveBeenCalled();
    expect(mockStartWhyMira).not.toHaveBeenCalled();
  });

  it('renders a "Why use MIRA?" button that starts the prologue', async () => {
    const user = userEvent.setup();
    await renderLoginView();
    const whyBtn = screen.getByRole('button', { name: /why use mira/i });
    expect(whyBtn).toBeInTheDocument();
    await user.click(whyBtn);
    expect(mockStartWhyMira).toHaveBeenCalled();
    expect(mockStartTour).not.toHaveBeenCalled();
  });
});

describe('LoginView — successful login', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('calls POST /auth/login with credentials', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(true, { token: 'jwt-tok', role: 'user' })
    );
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'secret');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/auth/login',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ username: 'alice', password: 'secret' }),
        })
      );
    });
  });

  it('stores token and role in localStorage on success', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(true, { token: 'jwt-tok', role: 'user' })
    );
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'secret');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() => {
      expect(localStorage.getItem('mira:token')).toBe('jwt-tok');
      expect(localStorage.getItem('mira:role')).toBe('user');
    });
  });

  it('navigates to user home when role is user', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(true, { token: 'jwt-tok', role: 'user' })
    );
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'secret');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('user-home'));
  });

  it('navigates to manager home when role is manager', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(true, { token: 'jwt-tok', role: 'manager' })
    );
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'admin');
    await user.type(screen.getByLabelText(/password/i), 'changeme');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('manager-home'));
  });
});

describe('LoginView — failed login', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('shows an error message on 401', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(false, { detail: 'Invalid credentials' }, 401)
    );
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'wrong');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() =>
      expect(screen.getByText(/invalid credentials/i)).toBeInTheDocument()
    );
  });

  it('does not navigate on 401', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(false, { detail: 'Invalid credentials' }, 401)
    );
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'wrong');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() => screen.getByText(/invalid credentials/i));
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});

describe('LoginView — expired LTI session notice', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('shows the re-open-from-Canvas notice when the lti-expired flag is set', async () => {
    localStorage.setItem('mira:lti-session-expired', '1');
    await renderLoginView();
    expect(
      screen.getByText(/re-open mira from your canvas course/i),
    ).toBeInTheDocument();
  });

  it('does not show the notice for a normal (password) login screen', async () => {
    await renderLoginView();
    expect(
      screen.queryByText(/re-open mira from your canvas course/i),
    ).not.toBeInTheDocument();
  });

  it('clears the lti-expired flag after a successful password login', async () => {
    localStorage.setItem('mira:lti-session-expired', '1');
    mockFetch.mockReturnValueOnce(
      makeLoginResponse(true, { token: 'jwt-tok', role: 'user' }),
    );
    const user = userEvent.setup();
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'secret');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() =>
      expect(localStorage.getItem('mira:lti-session-expired')).toBeNull(),
    );
  });
});

describe('LoginView — rate limited (429)', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  function make429Response(retryAfter?: string) {
    return Promise.resolve({
      ok: false,
      status: 429,
      headers: new Headers(retryAfter ? { 'Retry-After': retryAfter } : {}),
      json: () => Promise.resolve({ detail: 'Too many failed login attempts' }),
    } as unknown as Response);
  }

  it('shows retry countdown from the Retry-After header', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(make429Response('2'));
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'wrong');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() =>
      expect(
        screen.getByText(/too many attempts — try again in 2 s/i)
      ).toBeInTheDocument()
    );
  });

  it('shows a generic too-many-attempts message when Retry-After is absent', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(make429Response());
    await renderLoginView();
    await user.type(screen.getByLabelText(/username/i), 'alice');
    await user.type(screen.getByLabelText(/password/i), 'wrong');
    await user.click(screen.getByRole('button', { name: /log in/i }));
    await waitFor(() =>
      expect(screen.getByText(/too many attempts/i)).toBeInTheDocument()
    );
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});
