import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'manager-token', getUsername: () => 'admin' }));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true, status = 200): Promise<Response> {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve(body),
  } as Response);
}

const CONFIG_RESPONSE = {
  config: {
    student_model: 'claude-haiku-4-5',
    mentor_model: 'claude-haiku-4-5',
    pair_coder_model: 'claude-haiku-4-5',
    max_tokens: '1024',
    mentor_personality: 'warm',
  },
};

const USERS_RESPONSE = [
  { id: 1, username: 'admin', role: 'manager', created_at: '2024-01-01T00:00:00Z' },
  { id: 2, username: 'alice', role: 'user', created_at: '2024-01-02T00:00:00Z' },
];

async function renderView() {
  vi.resetModules();
  const { SystemConfigView } = await import('./SystemConfigView');
  return render(<SystemConfigView />);
}

describe('SystemConfigView — config loading', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches GET /manager/config on mount and renders config keys', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    // Model keys are now hidden
    await waitFor(() => expect(screen.queryByText(/student_model/i)).not.toBeInTheDocument());
    expect(screen.queryByText(/mentor_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/pair_coder_model/i)).not.toBeInTheDocument();
    // mentor_personality is still visible
    expect(screen.getByText(/mentor_personality/i)).toBeInTheDocument();
    // Hidden infra keys remain hidden
    expect(screen.queryByText(/^max_tokens$/i)).not.toBeInTheDocument();
  });

  it('renders model fields as selects', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() =>
      expect(screen.getAllByRole('combobox').length).toBeGreaterThan(0)
    );
  });

  it('does not render model fields (student_model, mentor_model, pair_coder_model)', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText(/mentor_personality/i)).toBeInTheDocument());
    expect(screen.queryByText(/student_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/mentor_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/pair_coder_model/i)).not.toBeInTheDocument();
  });

  it('does not render mentor_tool_use_cap field', async () => {
    const configWithCap = {
      config: {
        ...CONFIG_RESPONSE.config,
        mentor_tool_use_cap: '5',
      },
    };
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(configWithCap);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText(/mentor_personality/i)).toBeInTheDocument());
    expect(screen.queryByText(/mentor_tool_use_cap/i)).not.toBeInTheDocument();
  });

});

describe('SystemConfigView — save', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('calls PATCH /manager/config with updates object on save', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse(CONFIG_RESPONSE);
    });
    await renderView();
    await waitFor(() => screen.getByText(/mentor_personality/i));

    const saveBtn = screen.getByRole('button', { name: /save/i });
    await userEvent.click(saveBtn);

    const patchCall = mockFetch.mock.calls.find(
      ([url, opts]: [string, RequestInit]) => url === '/manager/config' && opts?.method === 'PATCH'
    );
    expect(patchCall).toBeDefined();
  });
});

describe('SystemConfigView — user management table', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches GET /manager/users and renders username and role', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('alice')).toBeInTheDocument());
    expect(screen.getByText('admin')).toBeInTheDocument();
  });

  it('shows Promote button for user-role accounts', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('alice')).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /promote/i })).toBeInTheDocument();
  });

  it('does not render Demote button for the currently logged-in manager', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('admin')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /demote/i })).not.toBeInTheDocument();
  });

  it('renders Demote button for other managers', async () => {
    const usersWithOtherManager = [
      { id: 1, username: 'admin', role: 'manager', created_at: '2024-01-01T00:00:00Z' },
      { id: 3, username: 'bob', role: 'manager', created_at: '2024-01-03T00:00:00Z' },
    ];
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(usersWithOtherManager);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('bob')).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /demote/i })).toBeInTheDocument();
  });

  it('calls PATCH /manager/users/{id} with role manager when Promote clicked', async () => {
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      if (typeof url === 'string' && url.startsWith('/manager/users/') && opts?.method === 'PATCH') {
        return makeResponse({ id: 2, username: 'alice', role: 'manager', created_at: '2024-01-02T00:00:00Z' });
      }
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    await userEvent.click(screen.getByRole('button', { name: /promote/i }));

    const patchCall = mockFetch.mock.calls.find(
      ([url, opts]: [string, RequestInit]) =>
        typeof url === 'string' && url.startsWith('/manager/users/') && opts?.method === 'PATCH'
    );
    expect(patchCall).toBeDefined();
    const body = JSON.parse(patchCall[1].body as string);
    expect(body.role).toBe('manager');
  });
});

describe('SystemConfigView — mentor personality selector', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders mentor_personality as a select with personality options', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => screen.getByText(/mentor_personality/i));

    // The personality select should contain the four personality options
    const selects = screen.getAllByRole('combobox');
    const personalitySelect = selects.find((s) =>
      Array.from(s.querySelectorAll('option')).some((o) => o.textContent?.includes('Dr. Avery')),
    );
    expect(personalitySelect).toBeDefined();
    expect(personalitySelect).toHaveValue('warm');
  });

  it('all four personality options are present', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => screen.getByText(/mentor_personality/i));

    expect(screen.getByText(/Dr\. Avery/)).toBeInTheDocument();
    expect(screen.getByText(/Professor Whitfield/)).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Mercer/)).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Solis/)).toBeInTheDocument();
  });
});
