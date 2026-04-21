import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'user-token');
const mockGetUserRole = vi.fn(() => 'user' as 'user' | 'manager');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  getUserRole: () => mockGetUserRole(),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = { ok: boolean; status: number; json: () => Promise<unknown> };

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

async function renderView() {
  vi.resetModules();
  const { SettingsView } = await import('./SettingsView');
  return render(<SettingsView />);
}

describe('SettingsView — layout', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders sidebar with Account category', async () => {
    await renderView();
    expect(screen.getByText(/account/i)).toBeInTheDocument();
  });

  it('renders a Back button', async () => {
    await renderView();
    expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument();
  });

  it('Back button navigates to user-home for user role', async () => {
    mockGetUserRole.mockReturnValue('user');
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home');
  });

  it('Back button navigates to manager-home for manager role', async () => {
    mockGetUserRole.mockReturnValue('manager');
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith('manager-home');
  });
});

describe('SettingsView — Account category / Change Password form', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
  });

  it('renders the Change Password form when Account is selected', async () => {
    await renderView();
    expect(screen.getByLabelText(/current password/i)).toBeInTheDocument();
    expect(screen.getByLabelText('New Password')).toBeInTheDocument();
    expect(screen.getByLabelText(/confirm new password/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /change password/i })).toBeInTheDocument();
  });

  it('shows error when passwords do not match', async () => {
    await renderView();
    await userEvent.type(screen.getByLabelText(/current password/i), 'currentpass');
    await userEvent.type(screen.getByLabelText('New Password'), 'newpassword1');
    await userEvent.type(screen.getByLabelText(/confirm new password/i), 'differentpass');
    await userEvent.click(screen.getByRole('button', { name: /change password/i }));
    expect(screen.getByText(/passwords do not match/i)).toBeInTheDocument();
  });

  it('shows error when new password is shorter than 8 characters', async () => {
    await renderView();
    await userEvent.type(screen.getByLabelText(/current password/i), 'currentpass');
    await userEvent.type(screen.getByLabelText('New Password'), 'short');
    await userEvent.type(screen.getByLabelText(/confirm new password/i), 'short');
    await userEvent.click(screen.getByRole('button', { name: /change password/i }));
    expect(screen.getByText(/at least 8 characters/i)).toBeInTheDocument();
  });

  it('shows success message and clears form on successful submit', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ message: 'Password changed successfully' }));
    await renderView();

    await userEvent.type(screen.getByLabelText(/current password/i), 'currentpass');
    await userEvent.type(screen.getByLabelText('New Password'), 'newpassword1');
    await userEvent.type(screen.getByLabelText(/confirm new password/i), 'newpassword1');
    await userEvent.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() =>
      expect(screen.getByText(/password changed successfully/i)).toBeInTheDocument(),
    );
    expect((screen.getByLabelText(/current password/i) as HTMLInputElement).value).toBe('');
    expect((screen.getByLabelText('New Password') as HTMLInputElement).value).toBe('');
  });

  it('calls POST /auth/change-password with correct payload', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ message: 'Password changed successfully' }));
    await renderView();

    await userEvent.type(screen.getByLabelText(/current password/i), 'currentpass');
    await userEvent.type(screen.getByLabelText('New Password'), 'newpassword1');
    await userEvent.type(screen.getByLabelText(/confirm new password/i), 'newpassword1');
    await userEvent.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    const [url, opts] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/auth/change-password');
    expect(opts.method).toBe('POST');
    const body = JSON.parse(opts.body as string);
    expect(body.current_password).toBe('currentpass');
    expect(body.new_password).toBe('newpassword1');
  });

  it('shows inline error on 400 wrong current password', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'Current password is incorrect' }, false, 400),
    );
    await renderView();

    await userEvent.type(screen.getByLabelText(/current password/i), 'wrongpass');
    await userEvent.type(screen.getByLabelText('New Password'), 'newpassword1');
    await userEvent.type(screen.getByLabelText(/confirm new password/i), 'newpassword1');
    await userEvent.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() =>
      expect(screen.getByText(/current password is incorrect/i)).toBeInTheDocument(),
    );
  });

  it('shows generic error on unexpected failure', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'Internal server error' }, false, 500),
    );
    await renderView();

    await userEvent.type(screen.getByLabelText(/current password/i), 'currentpass');
    await userEvent.type(screen.getByLabelText('New Password'), 'newpassword1');
    await userEvent.type(screen.getByLabelText(/confirm new password/i), 'newpassword1');
    await userEvent.click(screen.getByRole('button', { name: /change password/i }));

    await waitFor(() =>
      expect(screen.getByText(/an error occurred/i)).toBeInTheDocument(),
    );
  });
});
