import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'manager-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = { ok: boolean; status: number; json: () => Promise<unknown> };

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

const USERS = [
  { id: 1, username: 'admin', role: 'manager', preferred_name: null, created_at: '2026-01-01T00:00:00Z' },
  { id: 2, username: 'alice', role: 'user', preferred_name: 'Alice', created_at: '2026-01-02T00:00:00Z' },
  { id: 3, username: 'bob', role: 'user', preferred_name: null, created_at: '2026-01-03T00:00:00Z' },
];

async function renderView() {
  vi.resetModules();
  const { UserManagementView } = await import('./UserManagementView');
  return render(<UserManagementView />);
}

describe('UserManagementView — user list', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches and renders the user list on mount', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => expect(screen.getByText('alice')).toBeInTheDocument());
    expect(screen.getByText('bob')).toBeInTheDocument();
    expect(screen.getByText('admin')).toBeInTheDocument();
  });

  it('renders columns: Username, Role, Preferred Name, Created, Actions', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));
    const table = screen.getByRole('table');
    expect(within(table).getAllByText(/username/i).length).toBeGreaterThan(0);
    expect(within(table).getAllByText(/role/i).length).toBeGreaterThan(0);
    expect(within(table).getAllByText(/preferred name/i).length).toBeGreaterThan(0);
    expect(within(table).getAllByText(/created/i).length).toBeGreaterThan(0);
    expect(within(table).getAllByText(/actions/i).length).toBeGreaterThan(0);
  });

  it('calls GET /manager/users with Bearer token', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    const [url, opts] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/manager/users');
    expect((opts.headers as Record<string, string>)['Authorization']).toBe('Bearer manager-token');
  });

  it('renders a Delete button for each user', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));
    const deleteButtons = screen.getAllByRole('button', { name: /delete/i });
    expect(deleteButtons.length).toBe(USERS.length);
  });

  it('shows preferred_name value when set', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('Alice'));
    expect(screen.getByText('Alice')).toBeInTheDocument();
  });
});

describe('UserManagementView — delete flow', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows confirmation dialog when Delete is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    const rows = screen.getAllByRole('row');
    const aliceRow = rows.find((r) => within(r).queryByText('alice'));
    const deleteBtn = within(aliceRow!).getByRole('button', { name: /delete/i });
    await userEvent.click(deleteBtn);

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText(/are you sure/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/alice/)).toBeInTheDocument();
  });

  it('calls DELETE /users/{username} after confirming', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    const rows = screen.getAllByRole('row');
    const aliceRow = rows.find((r) => within(r).queryByText('alice'));
    const deleteBtn = within(aliceRow!).getByRole('button', { name: /delete/i });
    await userEvent.click(deleteBtn);

    // DELETE response + subsequent GET /manager/users refresh
    mockFetch.mockReturnValueOnce(makeResponse(null, true, 204));
    mockFetch.mockReturnValueOnce(makeResponse(USERS.filter((u) => u.username !== 'alice')));

    const confirmBtn = screen.getByRole('button', { name: /confirm/i });
    await userEvent.click(confirmBtn);

    await waitFor(() => {
      const deleteCalls = mockFetch.mock.calls.filter(
        ([url, opts]: [string, RequestInit]) =>
          url === '/users/alice' && opts.method === 'DELETE',
      );
      expect(deleteCalls.length).toBe(1);
    });
  });

  it('shows error message if delete fails', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    const rows = screen.getAllByRole('row');
    const aliceRow = rows.find((r) => within(r).queryByText('alice'));
    const deleteBtn = within(aliceRow!).getByRole('button', { name: /delete/i });
    await userEvent.click(deleteBtn);

    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'Cannot delete your own account' }, false, 400),
    );

    const confirmBtn = screen.getByRole('button', { name: /confirm/i });
    await userEvent.click(confirmBtn);

    await waitFor(() =>
      expect(screen.getByText(/cannot delete your own account/i)).toBeInTheDocument(),
    );
  });
});

describe('UserManagementView — create form', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows username too short validation error', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    await userEvent.type(screen.getByLabelText(/username/i), 'ab');
    await userEvent.type(screen.getByLabelText(/password/i), 'securepassword');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));

    expect(screen.getByText(/at least 3/i)).toBeInTheDocument();
  });

  it('shows password too short validation error', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    await userEvent.type(screen.getByLabelText(/username/i), 'validuser');
    await userEvent.type(screen.getByLabelText(/password/i), 'short');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));

    expect(screen.getByText(/at least 8/i)).toBeInTheDocument();
  });

  it('calls POST /users with correct payload on submit', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    const newUser = { id: 4, username: 'newuser', role: 'user', preferred_name: null, created_at: '2026-01-04T00:00:00Z' };
    mockFetch.mockReturnValueOnce(makeResponse(newUser, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([...USERS, newUser]));

    await userEvent.type(screen.getByLabelText(/username/i), 'newuser');
    await userEvent.type(screen.getByLabelText(/password/i), 'securepassword');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));

    await waitFor(() => {
      const postCalls = mockFetch.mock.calls.filter(
        ([url, opts]: [string, RequestInit]) => url === '/users' && opts.method === 'POST',
      );
      expect(postCalls.length).toBe(1);
      const body = JSON.parse(postCalls[0][1].body as string);
      expect(body.username).toBe('newuser');
      expect(body.password).toBe('securepassword');
    });
  });

  it('clears the form after successful create', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    const newUser = { id: 4, username: 'newuser', role: 'user', preferred_name: null, created_at: '2026-01-04T00:00:00Z' };
    mockFetch.mockReturnValueOnce(makeResponse(newUser, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([...USERS, newUser]));

    const usernameInput = screen.getByLabelText(/username/i);
    const passwordInput = screen.getByLabelText(/password/i);
    await userEvent.type(usernameInput, 'newuser');
    await userEvent.type(passwordInput, 'securepassword');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));

    await waitFor(() => screen.getByText('newuser'));
    expect((usernameInput as HTMLInputElement).value).toBe('');
    expect((passwordInput as HTMLInputElement).value).toBe('');
  });

  it('shows inline error on 409 username taken', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Username already taken' }, false, 409));

    await userEvent.type(screen.getByLabelText(/username/i), 'alice');
    await userEvent.type(screen.getByLabelText(/password/i), 'securepassword');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));

    await waitFor(() =>
      expect(screen.getByText(/username already taken/i)).toBeInTheDocument(),
    );
  });
});

describe('UserManagementView — preferred name editing', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows inline name input when preferred_name cell is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    const rows = screen.getAllByRole('row');
    const bobRow = rows.find((r) => within(r).queryByText('bob'));
    // bob has no preferred name — click the "(none)" cell
    const nameCell = within(bobRow!).getByRole('button', { hidden: true });
    await userEvent.click(nameCell);

    expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument();
  });

  it('calls PATCH /manager/users/{id} with preferred_name on save', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    const rows = screen.getAllByRole('row');
    const bobRow = rows.find((r) => within(r).queryByText('bob'));
    const nameCell = within(bobRow!).getByRole('button', { hidden: true });
    await userEvent.click(nameCell);

    const updatedBob = { ...USERS[2], preferred_name: 'Bobby' };
    mockFetch.mockReturnValueOnce(makeResponse(updatedBob));

    await userEvent.type(screen.getByLabelText(/preferred name/i), 'Bobby');
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() => {
      const patchCall = mockFetch.mock.calls.find(
        ([url, opts]: [string, RequestInit]) =>
          url === '/manager/users/3' && opts.method === 'PATCH',
      );
      expect(patchCall).toBeDefined();
      const body = JSON.parse(patchCall![1].body as string);
      expect(body.preferred_name).toBe('Bobby');
    });
  });

  it('shows error when PATCH fails', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    const rows = screen.getAllByRole('row');
    const bobRow = rows.find((r) => within(r).queryByText('bob'));
    const nameCell = within(bobRow!).getByRole('button', { hidden: true });
    await userEvent.click(nameCell);

    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'error' }, false, 500));

    await userEvent.type(screen.getByLabelText(/preferred name/i), 'Bobby');
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() =>
      expect(screen.getByText(/failed to save name/i)).toBeInTheDocument(),
    );
  });

  it('hides the input when Cancel is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    const rows = screen.getAllByRole('row');
    const bobRow = rows.find((r) => within(r).queryByText('bob'));
    const nameCell = within(bobRow!).getByRole('button', { hidden: true });
    await userEvent.click(nameCell);

    expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /cancel/i }));
    expect(screen.queryByLabelText(/preferred name/i)).not.toBeInTheDocument();
  });
});

describe('UserManagementView — navigation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('navigates back to manager-home when Back button is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith('manager-home');
  });
});
