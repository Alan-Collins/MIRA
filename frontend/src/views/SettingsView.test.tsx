import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'user-token');
const mockGetUserRole = vi.fn(() => 'user' as 'user' | 'manager');
const mockGetUsername = vi.fn(() => 'testuser');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  getUserRole: () => mockGetUserRole(),
  getUsername: () => mockGetUsername(),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = { ok: boolean; status: number; json: () => Promise<unknown> };

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

function makeMeResponse(
  preferred_name: string | null = null,
  role: 'user' | 'manager' = 'user',
  mentor_personality: string | null = null,
) {
  return makeResponse({ username: 'testuser', role, preferred_name, mentor_personality });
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
    mockFetch.mockReturnValueOnce(makeMeResponse());
  });

  it('renders sidebar with Account category', async () => {
    await renderView();
    expect(screen.getByText(/account/i)).toBeInTheDocument();
  });

  it('does not render a Back button (the app shell owns navigation)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: /back/i })).not.toBeInTheDocument();
  });
});

describe('SettingsView — Account category / Preferred Name form', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
  });

  it('renders the Preferred Name input in the Account section', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse('Alex'));
    await renderView();
    await waitFor(() =>
      expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument(),
    );
  });

  it('pre-populates the input with the current preferred_name', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse('Alex'));
    await renderView();
    await waitFor(() =>
      expect((screen.getByLabelText(/preferred name/i) as HTMLInputElement).value).toBe('Alex'),
    );
  });

  it('caps the input at the length the backend accepts', async () => {
    // PATCH /auth/me rejects a preferred_name over MAX_PREFERRED_NAME (60) with
    // a 422, which this form can only report as a generic failure. Keep the two
    // bounds equal so the student is stopped by the field, not by a save error.
    mockFetch.mockReturnValueOnce(makeMeResponse('Alex'));
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument());
    const input = screen.getByLabelText(/preferred name/i) as HTMLInputElement;
    expect(input.maxLength).toBe(60);
  });

  it('calls PATCH /auth/me with the new name on submit', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null));
    mockFetch.mockReturnValueOnce(makeMeResponse('Jordan'));
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument());
    await userEvent.clear(screen.getByLabelText(/preferred name/i));
    await userEvent.type(screen.getByLabelText(/preferred name/i), 'Jordan');
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));
    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const [url, opts] = mockFetch.mock.calls[1] as [string, RequestInit];
    expect(url).toBe('/auth/me');
    expect(opts.method).toBe('PATCH');
    const body = JSON.parse(opts.body as string);
    expect(body.preferred_name).toBe('Jordan');
  });

  it('shows Saved confirmation after successful submit', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null));
    mockFetch.mockReturnValueOnce(makeMeResponse('Jordan'));
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument());
    await userEvent.type(screen.getByLabelText(/preferred name/i), 'Jordan');
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));
    await waitFor(() => expect(screen.getByText(/saved/i)).toBeInTheDocument());
  });

  it('shows error message when save fails', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null));
    mockFetch.mockReturnValueOnce(makeResponse({}, false, 500));
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument());
    await userEvent.type(screen.getByLabelText(/preferred name/i), 'Jordan');
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));
    await waitFor(() => expect(screen.getByText(/failed to save/i)).toBeInTheDocument());
  });
});

describe('SettingsView — Account category / Mentor Personality form', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
  });

  it('renders the mentor personality selector in the Account section', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null, 'user', 'socratic'));
    await renderView();
    await waitFor(() =>
      expect(screen.getByLabelText(/mentor personality/i)).toBeInTheDocument(),
    );
  });

  it('pre-populates the selector with the current mentor_personality', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null, 'user', 'formal'));
    await renderView();
    await waitFor(() =>
      expect((screen.getByLabelText(/mentor personality/i) as HTMLSelectElement).value).toBe('formal'),
    );
  });

  it('defaults the selector to socratic when the user has no personality set', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null, 'user', null));
    await renderView();
    await waitFor(() =>
      expect((screen.getByLabelText(/mentor personality/i) as HTMLSelectElement).value).toBe('socratic'),
    );
  });

  it('calls PATCH /auth/me with the chosen mentor_personality on save', async () => {
    mockFetch.mockReturnValueOnce(makeMeResponse(null, 'user', 'socratic'));
    mockFetch.mockReturnValueOnce(makeMeResponse(null, 'user', 'warm'));
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/mentor personality/i)).toBeInTheDocument());
    await userEvent.selectOptions(screen.getByLabelText(/mentor personality/i), 'warm');
    await userEvent.click(screen.getByRole('button', { name: /save personality/i }));
    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const [url, opts] = mockFetch.mock.calls[1] as [string, RequestInit];
    expect(url).toBe('/auth/me');
    expect(opts.method).toBe('PATCH');
    const body = JSON.parse(opts.body as string);
    expect(body.mentor_personality).toBe('warm');
  });
});

describe('SettingsView — Account category / Change Password form', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
    mockFetch.mockReturnValueOnce(makeMeResponse());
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

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const [url, opts] = mockFetch.mock.calls[1] as [string, RequestInit];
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

// ---------------------------------------------------------------------------
// Data / Export section
// ---------------------------------------------------------------------------

function makeBlobResponse(ok = true) {
  const blob = new Blob(['PK'], { type: 'application/zip' });
  return Promise.resolve({ ok, status: ok ? 200 : 500, blob: () => Promise.resolve(blob) });
}

describe('SettingsView — Data category', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
    mockGetUsername.mockReturnValue('testuser');
    mockFetch.mockReturnValueOnce(makeMeResponse());
  });

  it('shows a Data category in the sidebar', async () => {
    await renderView();
    expect(screen.getByText('Data')).toBeInTheDocument();
  });

  it('shows Export My Data button when Data tab is active', async () => {
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.getByRole('button', { name: /export my data/i })).toBeInTheDocument();
  });

  it('does not show Export All Users button for regular users', async () => {
    mockGetUserRole.mockReturnValue('user');
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.queryByRole('button', { name: /export all users/i })).not.toBeInTheDocument();
  });

  it('shows Export All Users button for managers', async () => {
    mockGetUserRole.mockReturnValue('manager');
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.getByRole('button', { name: /export all users/i })).toBeInTheDocument();
  });

  it('does not show the Response Delays button for regular users', async () => {
    mockGetUserRole.mockReturnValue('user');
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.queryByRole('button', { name: /response delays/i })).not.toBeInTheDocument();
  });

  it('shows the Response Delays (CSV) button for managers and downloads from the stats endpoint', async () => {
    mockGetUserRole.mockReturnValue('manager');
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    const btn = screen.getByRole('button', { name: /response delays \(csv\)/i });
    expect(btn).toBeInTheDocument();

    vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:fake'), revokeObjectURL: vi.fn() });
    mockFetch.mockResolvedValueOnce({ ok: true, blob: () => Promise.resolve(new Blob(['conv_id,kind,gap_seconds\n'])) });
    await userEvent.click(btn);
    expect(mockFetch).toHaveBeenCalledWith(
      '/manager/stats/response-delays.csv',
      expect.objectContaining({ headers: expect.objectContaining({ Authorization: expect.stringContaining('Bearer') }) }),
    );
  });
});

describe('SettingsView — What MIRA records transparency section', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
    mockGetUsername.mockReturnValue('testuser');
    mockFetch.mockReturnValueOnce(makeMeResponse());
  });

  it('shows the "What MIRA records about you" heading in the Data tab', async () => {
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.getByText(/what mira records about you/i)).toBeInTheDocument();
  });


  it('states the retention window as "until deleted" when no window is set', async () => {
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.getByText(/until.*delete/i)).toBeInTheDocument();
  });

  it('mentions the student can download and request deletion of their data', async () => {
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    expect(screen.getByText(/request.*deletion/i)).toBeInTheDocument();
  });
});

describe('SettingsView — Export My Data button', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('user');
    mockGetUsername.mockReturnValue('testuser');
    mockFetch.mockReturnValueOnce(makeMeResponse());
    vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:fake'), revokeObjectURL: vi.fn() });
  });

  it('calls GET /export/me with Bearer token', async () => {
    mockFetch.mockReturnValueOnce(makeBlobResponse());
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    await userEvent.click(screen.getByRole('button', { name: /export my data/i }));
    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const [url, opts] = mockFetch.mock.calls[1] as [string, RequestInit];
    expect(url).toBe('/export/me');
    expect((opts.headers as Record<string, string>)['Authorization']).toBe('Bearer user-token');
  });

  it('shows error alert when export request fails', async () => {
    mockFetch.mockReturnValueOnce(makeBlobResponse(false));
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    await userEvent.click(screen.getByRole('button', { name: /export my data/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument());
  });
});

describe('SettingsView — Export All Users button (manager)', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetUserRole.mockReturnValue('manager');
    mockFetch.mockReturnValueOnce(makeMeResponse(null, 'manager'));
    vi.stubGlobal('URL', { createObjectURL: vi.fn(() => 'blob:fake'), revokeObjectURL: vi.fn() });
  });

  it('calls GET /export/all with Bearer token', async () => {
    mockFetch.mockReturnValueOnce(makeBlobResponse());
    await renderView();
    await userEvent.click(screen.getByText('Data'));
    await userEvent.click(screen.getByRole('button', { name: /export all users/i }));
    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    const [url, opts] = mockFetch.mock.calls[1] as [string, RequestInit];
    expect(url).toBe('/export/all');
    expect((opts.headers as Record<string, string>)['Authorization']).toBe('Bearer user-token');
  });
});
