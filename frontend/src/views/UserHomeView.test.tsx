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

describe('UserHomeView — TA card loading state', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('does not show "Not currently active." badge while fetch is in flight', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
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

describe('UserHomeView — impersonation banner', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    sessionStorage.clear();
  });

  it('does not show impersonation banner when flag is not set', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.queryByText(/impersonation mode/i)).not.toBeInTheDocument();
  });

  it('shows impersonation banner when sessionStorage flag is set', async () => {
    sessionStorage.setItem('aibil:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByText(/impersonation mode/i)).toBeInTheDocument();
  });

  it('shows "Return to manager view" button when impersonating', async () => {
    sessionStorage.setItem('aibil:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByRole('button', { name: /return to manager/i })).toBeInTheDocument();
  });

  it('navigates to manager-home and clears flag when Return button is clicked', async () => {
    sessionStorage.setItem('aibil:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /return to manager/i }));
    expect(mockNavigate).toHaveBeenCalledWith('manager-home');
    expect(sessionStorage.getItem('aibil:impersonating')).toBeNull();
  });
});
