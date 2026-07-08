import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({
  clearToken: vi.fn(),
  getToken: () => 'test-token',
  getUserRole: () => 'manager',
  logout: vi.fn(),
}));
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 500,
    json: () => Promise.resolve(body),
  } as Response);
}

async function renderView() {
  vi.resetModules();
  const { ManagerHomeView } = await import('./ManagerHomeView');
  return render(<ManagerHomeView />);
}

describe('ManagerHomeView — Settings card', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockFetch.mockReset();
    mockFetch.mockReturnValue(makeResponse({ unread_count: 0 }));
  });

  it('renders a Settings card', async () => {
    await renderView();
    expect(screen.getByText(/settings/i)).toBeInTheDocument();
  });

  it('navigates to settings route when Settings card is clicked', async () => {
    await renderView();

    const settingsCard = screen.getByText(/^settings$/i).closest('[role="button"]');
    await userEvent.click(settingsCard!);

    expect(mockNavigate).toHaveBeenCalledWith('settings');
  });

  it('renders and navigates from an Issue Reports card', async () => {
    await renderView();

    const card = screen.getByText(/^issue reports$/i).closest('[role="button"]');
    await userEvent.click(card!);

    expect(mockNavigate).toHaveBeenCalledWith('issue-reports');
  });

  it('does not render header chrome (bell, View as User, logout live in the app shell)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: /notifications/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /view as user/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /log out/i })).not.toBeInTheDocument();
  });
});
