import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'user-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  clearToken: vi.fn(),
  getUserRole: () => 'user',
  logout: vi.fn(),
  authedFetch: (input: RequestInfo | URL, init: RequestInit = {}) =>
    fetch(input, { ...init, headers: { Authorization: `Bearer ${mockGetToken()}` } }),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

async function renderView() {
  vi.resetModules();
  const { UserHomeView } = await import('./UserHomeView');
  return render(<UserHomeView />);
}

describe('UserHomeView — Settings card', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders a Settings card', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByText(/settings/i)).toBeInTheDocument();
  });

  it('navigates to settings route when Settings card is clicked', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();

    const settingsCard = screen.getByText(/^settings$/i).closest('[role="button"]');
    await userEvent.click(settingsCard!);

    expect(mockNavigate).toHaveBeenCalledWith('settings');
  });
});

describe('UserHomeView — Help card', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders a Help & Guides card', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByText(/help & guides/i)).toBeInTheDocument();
  });

  it('navigates to the help route when the Help card is clicked', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();

    const helpCard = screen.getByText(/help & guides/i).closest('[role="button"]');
    await userEvent.click(helpCard!);

    expect(mockNavigate).toHaveBeenCalledWith('help');
  });
});

describe('UserHomeView — card navigation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('TA Office Hours card is active during loading (defaults to count=1)', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('.card');
    expect(taCard).toHaveClass('card--active');
    expect(taCard).not.toHaveClass('card--inactive');
  });

  it('Pair Coding card is active during loading (defaults to count=1)', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    const pairCard = screen.getByText('Pair Coding').closest('.card');
    expect(pairCard).toHaveClass('card--active');
    expect(pairCard).not.toHaveClass('card--inactive');
  });

  it('clicking TA Office Hours navigates to exercise-list with ta_office_hours kind', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('[role="button"]')!;
    await userEvent.click(taCard);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'ta_office_hours' });
  });

  it('clicking Pair Coding navigates to exercise-list with pair_coding kind', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    const pairCard = screen.getByText('Pair Coding').closest('[role="button"]')!;
    await userEvent.click(pairCard);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'pair_coding' });
  });

  it('clicking Broken Code navigates to exercise-list with broken_code kind', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    const card = screen.getByText('Broken Code').closest('[role="button"]')!;
    await userEvent.click(card);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'broken_code' });
  });
});

describe('UserHomeView — exercise counts and card state', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches /exercises/counts on mount', async () => {
    mockFetch.mockReturnValue(
      Promise.resolve({ ok: true, json: () => Promise.resolve({ counts: { ta_office_hours: 2, pair_coding: 0 } }) })
    );
    await renderView();
    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith(
      '/exercises/counts',
      expect.objectContaining({ headers: expect.objectContaining({ Authorization: 'Bearer user-token' }) })
    ));
  });

  it('applies card--disabled to TA card when count is 0', async () => {
    mockFetch.mockReturnValue(
      Promise.resolve({ ok: true, json: () => Promise.resolve({ counts: { ta_office_hours: 0, pair_coding: 3 } }) })
    );
    await renderView();
    await waitFor(() => {
      const taCard = screen.getByText('TA Office Hours').closest('.card');
      expect(taCard).toHaveClass('card--disabled');
      expect(taCard).not.toHaveClass('card--active');
    });
  });

  it('applies card--active to TA card when count is > 0', async () => {
    mockFetch.mockReturnValue(
      Promise.resolve({ ok: true, json: () => Promise.resolve({ counts: { ta_office_hours: 1, pair_coding: 0 } }) })
    );
    await renderView();
    await waitFor(() => {
      const taCard = screen.getByText('TA Office Hours').closest('.card');
      expect(taCard).toHaveClass('card--active');
      expect(taCard).not.toHaveClass('card--disabled');
    });
  });

  it('does not grey out cards during loading (defaults to count=1)', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('.card');
    expect(taCard).toHaveClass('card--active');
    expect(taCard).not.toHaveClass('card--disabled');
  });
});

describe('UserHomeView — shell dashboard (no header chrome)', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    sessionStorage.clear();
  });

  it('does not render its own logout button (the app shell owns it)', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.queryByRole('button', { name: /log out/i })).not.toBeInTheDocument();
  });

  it('does not render an impersonation banner even when the flag is set (the app shell owns it)', async () => {
    sessionStorage.setItem('mira:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.queryByText(/impersonation mode/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/viewing as student/i)).not.toBeInTheDocument();
  });
});
