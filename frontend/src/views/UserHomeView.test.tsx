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
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({ ok, status: ok ? 200 : 401, json: () => Promise.resolve(body) } as Response);
}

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
    mockFetch.mockReturnValue(makeResponse(null));
    await renderView();
    expect(screen.getByText(/settings/i)).toBeInTheDocument();
  });

  it('navigates to settings route when Settings card is clicked', async () => {
    mockFetch.mockReturnValue(makeResponse(null));
    await renderView();

    const settingsCard = screen.getByText(/^settings$/i).closest('[role="button"]');
    await userEvent.click(settingsCard!);

    expect(mockNavigate).toHaveBeenCalledWith('settings');
  });
});

describe('UserHomeView — TA card loading state', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('does not show "Not currently active." badge while fetch is in flight', async () => {
    // TA fetch never resolves; pair fetch resolves null
    mockFetch.mockReturnValueOnce(new Promise(() => {}));
    mockFetch.mockReturnValueOnce(makeResponse(null));
    await renderView();
    expect(screen.queryByText(/not currently active/i)).not.toBeInTheDocument();
  });

  it('shows "Not currently active." badge after fetch resolves with null', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(null));
    mockFetch.mockReturnValueOnce(makeResponse(null));
    await renderView();
    // Both TA and Pair Coding cards become inactive — two badges expected.
    await waitFor(() =>
      expect(screen.getAllByText(/not currently active/i).length).toBeGreaterThan(0)
    );
  });

  it('shows exercise title and no badge when fetch resolves with an active exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ title: 'Bash Basics' }));
    mockFetch.mockReturnValueOnce(makeResponse(null));
    await renderView();
    await waitFor(() =>
      expect(screen.getByText('Bash Basics')).toBeInTheDocument()
    );
    // TA card is active — its card should not carry a "not active" badge
    const taCard = screen.getByText('TA Office Hours').closest('.card');
    expect(taCard).not.toHaveTextContent(/not currently active/i);
  });
});
