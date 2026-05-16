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

  it('renders an Instructor Assistant card', async () => {
    await renderView();
    expect(screen.getByText(/instructor assistant/i)).toBeInTheDocument();
  });

  it('navigates to instructor-assistant when Instructor Assistant card is clicked', async () => {
    await renderView();

    const card = screen.getByText(/^instructor assistant$/i).closest('[role="button"]');
    await userEvent.click(card!);

    expect(mockNavigate).toHaveBeenCalledWith('instructor-assistant');
  });

  it('renders and navigates from an Issue Reports card', async () => {
    await renderView();

    const card = screen.getByText(/^issue reports$/i).closest('[role="button"]');
    await userEvent.click(card!);

    expect(mockNavigate).toHaveBeenCalledWith('issue-reports');
  });

  it('shows unread issue notifications and can dismiss one as read', async () => {
    mockFetch.mockReset();
    mockFetch.mockReturnValueOnce(makeResponse({ unread_count: 1 }));
    mockFetch.mockReturnValueOnce(makeResponse([
      {
        id: 5,
        title: 'Runtime error',
        username: 'alice',
        exercise_title: 'Pair Drill',
        read_at: null,
        conv_id: 'pair-5',
        created_at: '2026-05-16T12:00:00Z',
      },
    ]));
    mockFetch.mockReturnValueOnce(makeResponse({ id: 5, read_at: 'now' }));

    await renderView();
    expect(await screen.findByRole('button', { name: /notifications.*1/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /notifications.*1/i }));
    expect(await screen.findByText('Runtime error')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /dismiss runtime error/i }));

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/manager/issue-reports/5',
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({ read: true }),
        }),
      );
    });
  });
});
