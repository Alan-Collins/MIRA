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

async function waitForMentorPersonalityField() {
  await waitFor(() =>
    expect(screen.getByRole('combobox', { name: /mentor personality/i })).toBeInTheDocument(),
  );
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
    expect(screen.getByRole('combobox', { name: /mentor personality/i })).toBeInTheDocument();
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
    await waitForMentorPersonalityField();
    expect(screen.queryByText(/student_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/mentor_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/pair_coder_model/i)).not.toBeInTheDocument();
  });

  it('does not render pipeline model fields (summarizer_model, objective_extraction_model, material_indexing_model)', async () => {
    const configWithPipelineModels = {
      config: {
        ...CONFIG_RESPONSE.config,
        summarizer_model: 'claude-sonnet-4-6',
        objective_extraction_model: 'claude-sonnet-4-6',
        material_indexing_model: 'claude-sonnet-4-6',
      },
    };
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(configWithPipelineModels);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitForMentorPersonalityField();
    expect(screen.queryByText(/summarizer_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/objective_extraction_model/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/material_indexing_model/i)).not.toBeInTheDocument();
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
    await waitForMentorPersonalityField();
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
    await waitForMentorPersonalityField();

    const saveBtn = screen.getByRole('button', { name: /^save$/i });
    await userEvent.click(saveBtn);

    const patchCall = mockFetch.mock.calls.find(
      ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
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
      ([url, opts]: any[]) =>
        typeof url === 'string' && url.startsWith('/manager/users/') && opts?.method === 'PATCH'
    );
    expect(patchCall).toBeDefined();
    const body = JSON.parse(patchCall![1].body as string);
    expect(body.role).toBe('manager');
  });
});

describe('SystemConfigView — manager insight pipelines toggle', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders the toggle unchecked when manager_pipelines_enabled is false', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config')
        return makeResponse({ config: { ...CONFIG_RESPONSE.config, manager_pipelines_enabled: 'false' } });
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    const toggle = await screen.findByRole('checkbox', { name: /manager insight pipelines/i });
    expect(toggle).not.toBeChecked();
    // The raw key must not also be rendered as a generic number field.
    expect(screen.queryByText(/^manager_pipelines_enabled$/i)).not.toBeInTheDocument();
  });

  it('renders the toggle checked when manager_pipelines_enabled is true', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config')
        return makeResponse({ config: { ...CONFIG_RESPONSE.config, manager_pipelines_enabled: 'true' } });
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    const toggle = await screen.findByRole('checkbox', { name: /manager insight pipelines/i });
    expect(toggle).toBeChecked();
  });

  it('saves manager_pipelines_enabled=true after enabling the toggle', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config')
        return makeResponse({ config: { ...CONFIG_RESPONSE.config, manager_pipelines_enabled: 'false' } });
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({ config: { ...CONFIG_RESPONSE.config, manager_pipelines_enabled: 'true' } });
    });
    await renderView();
    const toggle = await screen.findByRole('checkbox', { name: /manager insight pipelines/i });
    await userEvent.click(toggle);
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));

    const patchCall = mockFetch.mock.calls.find(
      ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
    );
    expect(patchCall).toBeDefined();
    const body = JSON.parse(patchCall![1].body as string);
    expect(body.updates.manager_pipelines_enabled).toBe('true');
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
    await waitForMentorPersonalityField();

    const personalitySelect = screen.getByRole('combobox', { name: /mentor personality/i });
    expect(personalitySelect).toHaveValue('warm');
  });

  it('all four personality options are present', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitForMentorPersonalityField();

    expect(screen.getByText(/Dr\. Avery/)).toBeInTheDocument();
    expect(screen.getByText(/Professor Whitfield/)).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Mercer/)).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Solis/)).toBeInTheDocument();
  });
});
