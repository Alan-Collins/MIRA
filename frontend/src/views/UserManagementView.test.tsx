import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'manager-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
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

  it('caps the inline name editor at the length the backend accepts', async () => {
    // PATCH /manager/users/{id} 422s above MAX_PREFERRED_NAME (60); the inline
    // editor reports that only as "Failed to save name", so match the bound.
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('Alice'));
    await userEvent.click(screen.getByText('Alice'));
    const input = screen.getByLabelText('Preferred name') as HTMLInputElement;
    expect(input.maxLength).toBe(60);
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
        ([url, opts]: any[]) =>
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

    expect(screen.getByText(/at least 12/i)).toBeInTheDocument();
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
        ([url, opts]: any[]) => url === '/users' && opts.method === 'POST',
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

    // bob has no preferred name — scope within his row to click the "(none)" cell
    const rows = screen.getAllByRole('row');
    const bobRow = rows.find((r) => within(r).queryByText('bob'));
    await userEvent.click(within(bobRow!).getByTitle('Click to edit'));

    expect(screen.getByLabelText(/preferred name/i)).toBeInTheDocument();
  });

  it('calls PATCH /manager/users/{id} with preferred_name on save', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    // alice has preferred_name 'Alice' — click her name cell
    const aliceName = screen.getByText('Alice');
    await userEvent.click(aliceName);

    const updatedAlice = { ...USERS[1], preferred_name: 'AliceNew' };
    mockFetch.mockReturnValueOnce(makeResponse(updatedAlice));

    const nameInput = screen.getByLabelText(/preferred name/i);
    await userEvent.clear(nameInput);
    await userEvent.type(nameInput, 'AliceNew');
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() => {
      const patchCall = mockFetch.mock.calls.find(
        ([url, opts]: any[]) =>
          url === '/manager/users/2' && opts.method === 'PATCH',
      );
      expect(patchCall).toBeDefined();
      const body = JSON.parse(patchCall![1].body as string);
      expect(body.preferred_name).toBe('AliceNew');
    });
  });

  it('shows error when PATCH fails', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    await userEvent.click(screen.getByText('Alice'));

    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'error' }, false, 500));

    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() =>
      expect(screen.getByText(/failed to save name/i)).toBeInTheDocument(),
    );
  });

  it('hides the input when Cancel is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('bob'));

    await userEvent.click(screen.getByText('Alice'));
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

  it('does not render a Back button (the app shell owns navigation)', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    expect(screen.queryByRole('button', { name: /back/i })).not.toBeInTheDocument();
  });
});

describe('UserManagementView — batch account creation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  async function openBatchWithRoster(roster: string) {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));
    await userEvent.type(screen.getByLabelText(/class roster/i), roster);
  }

  it('posts one entry per non-empty line', async () => {
    await openBatchWithRoster('carol\ndave\n\n  erin  \n');

    mockFetch.mockReturnValueOnce(
      makeResponse({ results: [], created: 0, skipped: 0, invalid: 0 }),
    );
    mockFetch.mockReturnValueOnce(makeResponse(USERS)); // post-batch list refresh
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    await waitFor(() => expect(mockFetch.mock.calls.length).toBeGreaterThan(1));
    expect(mockFetch.mock.calls[1][0]).toBe('/users/batch');
    const body = JSON.parse(mockFetch.mock.calls[1][1].body);
    expect(body.entries).toEqual([
      { username: 'carol', preferred_name: null },
      { username: 'dave', preferred_name: null },
      { username: 'erin', preferred_name: null },
    ]);
    expect(body.role).toBe('user');
  });

  it('parses an optional preferred name after a comma', async () => {
    await openBatchWithRoster('carol, Caro\ndave');

    mockFetch.mockReturnValueOnce(
      makeResponse({ results: [], created: 0, skipped: 0, invalid: 0 }),
    );
    mockFetch.mockReturnValueOnce(makeResponse(USERS)); // post-batch list refresh
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    await waitFor(() => expect(mockFetch.mock.calls.length).toBeGreaterThan(1));
    const body = JSON.parse(mockFetch.mock.calls[1][1].body);
    expect(body.entries[0]).toEqual({ username: 'carol', preferred_name: 'Caro' });
    expect(body.entries[1]).toEqual({ username: 'dave', preferred_name: null });
  });

  it('shows the generated credentials and the per-row status', async () => {
    await openBatchWithRoster('carol\nalice\nno');

    mockFetch.mockReturnValueOnce(
      makeResponse({
        results: [
          { username: 'carol', status: 'created', password: 'harbor-cactus-violin-mesa-42', preferred_name: null, detail: null },
          { username: 'alice', status: 'skipped', password: null, preferred_name: null, detail: 'username already exists' },
          { username: 'no', status: 'invalid', password: null, preferred_name: null, detail: 'username must be at least 3 characters' },
        ],
        created: 1,
        skipped: 1,
        invalid: 1,
      }),
    );
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    await waitFor(() =>
      expect(screen.getByText('harbor-cactus-violin-mesa-42')).toBeInTheDocument(),
    );
    const results = screen.getByTestId('batch-results');
    expect(within(results).getByText(/already exists/i)).toBeInTheDocument();
    expect(within(results).getByText(/at least 3 characters/i)).toBeInTheDocument();
  });

  it('warns that the passwords cannot be recovered later', async () => {
    await openBatchWithRoster('carol');

    mockFetch.mockReturnValueOnce(
      makeResponse({
        results: [{ username: 'carol', status: 'created', password: 'pw-one-two-three-11', preferred_name: null, detail: null }],
        created: 1,
        skipped: 0,
        invalid: 0,
      }),
    );
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    await waitFor(() => screen.getByTestId('batch-results'));
    expect(screen.getByText(/shown only once/i)).toBeInTheDocument();
  });

  it('offers a CSV download of the created credentials', async () => {
    await openBatchWithRoster('carol');

    mockFetch.mockReturnValueOnce(
      makeResponse({
        results: [{ username: 'carol', status: 'created', password: 'pw-one-two-three-11', preferred_name: null, detail: null }],
        created: 1,
        skipped: 0,
        invalid: 0,
      }),
    );
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    await waitFor(() => screen.getByTestId('batch-results'));
    expect(screen.getByRole('button', { name: /download csv/i })).toBeInTheDocument();
  });

  it('refreshes the account list after a successful batch', async () => {
    await openBatchWithRoster('carol');

    mockFetch.mockReturnValueOnce(
      makeResponse({
        results: [{ username: 'carol', status: 'created', password: 'pw-one-two-three-11', preferred_name: null, detail: null }],
        created: 1,
        skipped: 0,
        invalid: 0,
      }),
    );
    mockFetch.mockReturnValueOnce(
      makeResponse([...USERS, { id: 4, username: 'carol', role: 'user', preferred_name: null, created_at: '2026-01-04T00:00:00Z' }]),
    );
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    // Scoped to the accounts table — "carol" also appears in the credentials
    // panel, so an unscoped query would pass without the list ever reloading.
    await waitFor(() =>
      expect(within(screen.getByTestId('accounts-table')).getByText('carol')).toBeInTheDocument(),
    );
  });

  it('does not submit an empty roster', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/enter at least one username/i)).toBeInTheDocument();
  });

  it('surfaces a server error', async () => {
    await openBatchWithRoster('carol');

    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Nope' }, false, 500));
    await userEvent.click(screen.getByRole('button', { name: /create all accounts/i }));

    await waitFor(() => expect(screen.getByText(/nope/i)).toBeInTheDocument());
  });
});

describe('UserManagementView — password reset', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  async function clickResetFor(username: string) {
    mockFetch.mockReturnValueOnce(makeResponse(USERS));
    await renderView();
    await waitFor(() => screen.getByText(username));
    const row = screen.getByText(username).closest('tr') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: /reset password/i }));
  }

  it('asks for confirmation before resetting', async () => {
    await clickResetFor('alice');

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledTimes(1); // still just the initial list load
  });

  it('posts to the reset endpoint and shows the new password once confirmed', async () => {
    await clickResetFor('alice');

    mockFetch.mockReturnValueOnce(
      makeResponse({ username: 'alice', password: 'silver-otter-maple-quill-07' }),
    );
    await userEvent.click(screen.getByRole('button', { name: /^confirm$/i }));

    await waitFor(() =>
      expect(screen.getByText('silver-otter-maple-quill-07')).toBeInTheDocument(),
    );
    expect(mockFetch.mock.calls[1][0]).toBe('/manager/users/2/reset-password');
    expect(mockFetch.mock.calls[1][1].method).toBe('POST');
  });

  it('does not reset when the dialog is cancelled', async () => {
    await clickResetFor('alice');

    await userEvent.click(screen.getByRole('button', { name: /cancel/i }));

    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('surfaces a rejected reset', async () => {
    await clickResetFor('alice');

    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'Password login is not enabled for this account (Canvas/LTI)' }, false, 400),
    );
    await userEvent.click(screen.getByRole('button', { name: /^confirm$/i }));

    await waitFor(() =>
      expect(screen.getByText(/password login is not enabled/i)).toBeInTheDocument(),
    );
  });
});
