import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

// Mock navigation — LoginView calls this to redirect after login
const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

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
      expect(localStorage.getItem('aibil:token')).toBe('jwt-tok');
      expect(localStorage.getItem('aibil:role')).toBe('user');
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
