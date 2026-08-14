import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'manager-token', getUsername: () => 'admin', authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init) }));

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

const PROVIDERS_RESPONSE = {
  providers: [
    {
      name: 'anthropic',
      display_name: 'Anthropic (Claude)',
      configured: true,
      active: true,
      tiers: { fast: 'claude-haiku-4-5', balanced: 'claude-sonnet-4-6', best: 'claude-opus-4-8' },
      supports_reasoning_effort: false,
    },
    {
      name: 'openai',
      display_name: 'OpenAI',
      configured: false,
      active: false,
      tiers: { fast: 'gpt-5.6-luna', balanced: 'gpt-5.6-terra', best: 'gpt-5.6-sol' },
      supports_reasoning_effort: true,
    },
  ],
  model_tier_names: ['fast', 'balanced', 'best'],
  model_tier: 'balanced',
  reasoning_effort_levels: ['default', 'minimal', 'low', 'medium', 'high'],
  reasoning_effort: 'default',
};

function routedFetch(overrides: Record<string, unknown> = {}) {
  return (url: string) => {
    if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
    if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
    if (url === '/manager/llm/providers') return makeResponse(PROVIDERS_RESPONSE);
    return makeResponse(overrides[url] ?? {});
  };
}

/** Every provider configured, so any of them can be picked as the draft. */
function bothConfiguredFetch() {
  const bothConfigured = {
    ...PROVIDERS_RESPONSE,
    providers: PROVIDERS_RESPONSE.providers.map((p) => ({ ...p, configured: true })),
  };
  return (url: string) => {
    if (url === '/manager/config') return makeResponse(CONFIG_RESPONSE);
    if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
    if (url === '/manager/llm/providers') return makeResponse(bothConfigured);
    return makeResponse({});
  };
}

/** Draft the fixture provider that applies reasoning effort (openai). */
async function selectReasoningProvider() {
  const providerSelect = await screen.findByRole('combobox', { name: /active llm provider/i });
  await userEvent.selectOptions(providerSelect, 'openai');
}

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

describe('SystemConfigView — LLM provider section', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders the provider selector from GET /manager/llm/providers', async () => {
    mockFetch.mockImplementation(routedFetch());
    await renderView();
    const select = await screen.findByRole('combobox', { name: /active llm provider/i });
    expect(select).toHaveValue('anthropic');
    expect(screen.getByRole('option', { name: /Anthropic \(Claude\)/ })).toBeInTheDocument();
  });

  it('disables providers with no API key configured', async () => {
    mockFetch.mockImplementation(routedFetch());
    await renderView();
    await screen.findByRole('combobox', { name: /active llm provider/i });
    const openaiOption = screen.getByRole('option', { name: /OpenAI/ }) as HTMLOptionElement;
    expect(openaiOption.disabled).toBe(true);
    expect(openaiOption.textContent).toMatch(/no API key configured/i);
  });

  it('saves the selection via PATCH /manager/config with llm_provider', async () => {
    mockFetch.mockImplementation(routedFetch());
    await renderView();
    await screen.findByRole('combobox', { name: /active llm provider/i });

    const saveBtn = screen.getByRole('button', { name: /save provider/i });
    await userEvent.click(saveBtn);

    const patchCall = mockFetch.mock.calls.find(
      ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
    );
    expect(patchCall).toBeDefined();
    const body = JSON.parse(patchCall![1].body as string);
    expect(body.updates.llm_provider).toBe('anthropic');
  });

  it('renders the model-quality selector with the active provider models', async () => {
    mockFetch.mockImplementation(routedFetch());
    await renderView();
    const tierSelect = await screen.findByRole('combobox', { name: /model quality/i });
    expect(tierSelect).toHaveValue('balanced');
    // Options are labeled with the active (anthropic) provider's concrete models.
    expect(
      screen.getByRole('option', { name: /Balanced — claude-sonnet-4-6/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Fast — claude-haiku-4-5/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Best — claude-opus-4-8/ })).toBeInTheDocument();
  });

  it('model-quality options follow the selected provider', async () => {
    mockFetch.mockImplementation(bothConfiguredFetch());
    await renderView();
    await screen.findByRole('combobox', { name: /model quality/i });
    // Switch the provider draft to OpenAI; tier labels should show its models.
    const providerSelect = screen.getByRole('combobox', { name: /active llm provider/i });
    await userEvent.selectOptions(providerSelect, 'openai');
    expect(screen.getByRole('option', { name: /Balanced — gpt-5.6-terra/ })).toBeInTheDocument();
  });

  it('does not offer a reasoning-effort control', async () => {
    // Reasoning is pinned off deployment-wide (REASONING_EFFORT_ENABLED in
    // llm/base.py). The backend still reports levels and per-provider support,
    // so the absence has to be asserted or the control creeps back in.
    mockFetch.mockImplementation(bothConfiguredFetch());
    await renderView();
    await screen.findByRole('combobox', { name: /model quality/i });
    // Draft the one provider that reports supports_reasoning_effort, so the
    // absence is a real assertion rather than a vacuous one.
    await selectReasoningProvider();
    expect(screen.queryByRole('combobox', { name: /reasoning effort/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /save reasoning effort/i })).toBeNull();
  });

  it('never sends llm_reasoning_effort when saving other settings', async () => {
    mockFetch.mockImplementation(bothConfiguredFetch());
    await renderView();
    const tierSelect = await screen.findByRole('combobox', { name: /model quality/i });
    await userEvent.selectOptions(tierSelect, 'best');
    await userEvent.click(screen.getByRole('button', { name: /save model quality/i }));

    const patches = mockFetch.mock.calls.filter(
      ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
    );
    for (const [, opts] of patches) {
      expect(JSON.parse(opts.body as string).updates).not.toHaveProperty('llm_reasoning_effort');
    }
  });

  it('saves the tier via PATCH /manager/config with llm_model_tier', async () => {
    mockFetch.mockImplementation(routedFetch());
    await renderView();
    const tierSelect = await screen.findByRole('combobox', { name: /model quality/i });
    await userEvent.selectOptions(tierSelect, 'best');

    const saveBtn = screen.getByRole('button', { name: /save model quality/i });
    await userEvent.click(saveBtn);

    const patchCall = mockFetch.mock.calls.find(
      ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
    );
    expect(patchCall).toBeDefined();
    const body = JSON.parse(patchCall![1].body as string);
    expect(body.updates.llm_model_tier).toBe('best');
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

const PRICING_CONFIG = {
  config: {
    ...CONFIG_RESPONSE.config,
    llm_price_input: '3.00',
    llm_price_cache_write: '3.75',
    llm_price_cache_read: '0.30',
    llm_price_output: '15.00',
    llm_price_batch_input: '1.50',
    llm_price_batch_cache_write: '1.875',
    llm_price_batch_cache_read: '0.15',
    llm_price_batch_output: '7.50',
    student_spend_limit_usd: '1.50',
    student_spend_limit_period: 'day',
    usage_timezone: '',
  },
};

function pricingFetch(patchResponse?: () => Promise<Response>) {
  return (url: string, opts?: RequestInit) => {
    if (url === '/manager/config' && opts?.method === 'PATCH') {
      return patchResponse ? patchResponse() : makeResponse(PRICING_CONFIG);
    }
    if (url === '/manager/config') return makeResponse(PRICING_CONFIG);
    if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
    if (url === '/manager/llm/providers') return makeResponse(PROVIDERS_RESPONSE);
    return makeResponse({});
  };
}

function lastPricingPatch() {
  const calls = mockFetch.mock.calls.filter(
    ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
  );
  return JSON.parse(calls[calls.length - 1][1].body as string).updates;
}

describe('SystemConfigView — token pricing', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders standard and batch rows for all four rates', async () => {
    mockFetch.mockImplementation(pricingFetch());
    await renderView();

    expect(await screen.findByRole('spinbutton', { name: /standard input/i })).toHaveValue(3);
    expect(screen.getByRole('spinbutton', { name: /standard cache write/i })).toHaveValue(3.75);
    expect(screen.getByRole('spinbutton', { name: /standard cache read/i })).toHaveValue(0.3);
    expect(screen.getByRole('spinbutton', { name: /standard output/i })).toHaveValue(15);
    expect(screen.getByRole('spinbutton', { name: /batch input/i })).toHaveValue(1.5);
    expect(screen.getByRole('spinbutton', { name: /batch cache write/i })).toHaveValue(1.875);
    expect(screen.getByRole('spinbutton', { name: /batch cache read/i })).toHaveValue(0.15);
    expect(screen.getByRole('spinbutton', { name: /batch output/i })).toHaveValue(7.5);
  });

  it('saves an edited rate through PATCH /manager/config', async () => {
    mockFetch.mockImplementation(pricingFetch());
    await renderView();

    const input = await screen.findByRole('spinbutton', { name: /standard input/i });
    await userEvent.clear(input);
    await userEvent.type(input, '2.4');
    await userEvent.click(screen.getByRole('button', { name: /save pricing/i }));

    expect(lastPricingPatch().llm_price_input).toBe('2.4');
  });

  it('surfaces the server message when a rate is rejected', async () => {
    mockFetch.mockImplementation(
      pricingFetch(() =>
        makeResponse({ detail: 'llm_price_input must be a number.' }, false, 400)
      )
    );
    await renderView();

    await screen.findByRole('spinbutton', { name: /standard input/i });
    await userEvent.click(screen.getByRole('button', { name: /save pricing/i }));

    expect(await screen.findByText(/must be a number/i)).toBeInTheDocument();
  });

  it('does not render the price keys as generic settings fields', async () => {
    mockFetch.mockImplementation(pricingFetch());
    await renderView();
    await waitForMentorPersonalityField();

    expect(screen.queryByText(/llm_price_input/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/student_spend_limit_usd/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/usage_timezone/i)).not.toBeInTheDocument();
  });
});

describe('SystemConfigView — student spend limit', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders the limit amount and its period selector', async () => {
    mockFetch.mockImplementation(pricingFetch());
    await renderView();

    expect(await screen.findByRole('spinbutton', { name: /student spend limit/i })).toHaveValue(1.5);
    expect(screen.getByRole('combobox', { name: /limit period/i })).toHaveValue('day');
  });

  it('saves the limit and period together with the prices', async () => {
    mockFetch.mockImplementation(pricingFetch());
    await renderView();

    const amount = await screen.findByRole('spinbutton', { name: /student spend limit/i });
    await userEvent.clear(amount);
    await userEvent.type(amount, '10');
    await userEvent.selectOptions(screen.getByRole('combobox', { name: /limit period/i }), 'week');
    await userEvent.click(screen.getByRole('button', { name: /save pricing/i }));

    const updates = lastPricingPatch();
    expect(updates.student_spend_limit_usd).toBe('10');
    expect(updates.student_spend_limit_period).toBe('week');
  });

  it('sends the usage timezone', async () => {
    mockFetch.mockImplementation(pricingFetch());
    await renderView();

    const tz = await screen.findByRole('textbox', { name: /usage timezone/i });
    await userEvent.type(tz, 'Europe/Dublin');
    await userEvent.click(screen.getByRole('button', { name: /save pricing/i }));

    expect(lastPricingPatch().usage_timezone).toBe('Europe/Dublin');
  });
});

describe('SystemConfigView — deferred (batch) processing', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  /** Config carrying the batch key, with a provider list we can vary. */
  function batchFetch(providers = PROVIDERS_RESPONSE, value = 'true') {
    return (url: string) => {
      if (url === '/manager/config') {
        return makeResponse({ config: { ...CONFIG_RESPONSE.config, batch_session_summaries: value } });
      }
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      if (url === '/manager/llm/providers') return makeResponse(providers);
      return makeResponse({});
    };
  }

  it('renders a named toggle rather than the raw config key', async () => {
    mockFetch.mockImplementation(batchFetch());
    await renderView();

    expect(
      await screen.findByRole('checkbox', { name: /batch session summaries/i })
    ).toBeChecked();
    // The key name is an implementation detail; it used to leak into the UI as
    // the only way a manager could learn the setting existed at all.
    expect(screen.queryByText('batch_session_summaries')).not.toBeInTheDocument();
    expect(screen.queryByText(/Batch session summaries.*number/i)).not.toBeInTheDocument();
  });

  it('disables the toggle when the active provider cannot batch', async () => {
    // Anthropic is active in PROVIDERS_RESPONSE and declares no batch API.
    mockFetch.mockImplementation(batchFetch());
    await renderView();

    const toggle = await screen.findByRole('checkbox', { name: /batch session summaries/i });
    expect(toggle).toBeDisabled();
    expect(screen.getByText(/does not support batch/i)).toBeInTheDocument();
  });

  it('enables the toggle when the active provider has a batch API', async () => {
    const providers = {
      ...PROVIDERS_RESPONSE,
      providers: [
        { ...PROVIDERS_RESPONSE.providers[0], active: false },
        { ...PROVIDERS_RESPONSE.providers[1], configured: true, active: true, supports_batch: true },
      ],
    };
    mockFetch.mockImplementation(batchFetch(providers));
    await renderView();

    const toggle = await screen.findByRole('checkbox', { name: /batch session summaries/i });
    expect(toggle).toBeEnabled();
  });

  it('saves the toggle through PATCH /manager/config', async () => {
    const providers = {
      ...PROVIDERS_RESPONSE,
      providers: [
        { ...PROVIDERS_RESPONSE.providers[0], active: false },
        { ...PROVIDERS_RESPONSE.providers[1], configured: true, active: true, supports_batch: true },
      ],
    };
    mockFetch.mockImplementation(batchFetch(providers));
    await renderView();

    await userEvent.click(
      await screen.findByRole('checkbox', { name: /batch session summaries/i })
    );
    await userEvent.click(screen.getByRole('button', { name: /^save$/i }));

    const calls = mockFetch.mock.calls.filter(
      ([url, opts]: any[]) => url === '/manager/config' && opts?.method === 'PATCH'
    );
    const updates = JSON.parse(calls[calls.length - 1][1].body as string).updates;
    expect(updates.batch_session_summaries).toBe('false');
  });
});
