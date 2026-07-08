import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const responses: Record<string, unknown> = {
  '/manager/stats/today': { active_users: 4, messages: 120, exercises_completed: 7 },
  '/manager/stats/live': { active_conversations: 2, active_sockets: 3, by_kind: { student: 2 } },
  '/manager/stats/summary': {
    by_kind: [
      { kind: 'student', session_count: 5, message_count: 40 },
      { kind: 'pair_coder', session_count: 3, message_count: 20 },
    ],
    by_user: [{ user_id: '1' }, { user_id: '2' }, { user_id: '3' }],
  },
};

vi.mock('../lib/auth', () => ({
  getToken: () => 'mgr-token',
  clearToken: vi.fn(),
  getUserRole: () => 'manager',
  logout: vi.fn(),
  authedFetch: (url: string) =>
    Promise.resolve({ ok: true, json: () => Promise.resolve(responses[url] ?? {}) } as Response),
}));

async function renderView() {
  vi.resetModules();
  const { ManagerHomeView } = await import('./ManagerHomeView');
  return render(<ManagerHomeView />);
}

beforeEach(() => {
  mockNavigate.mockReset();
});

describe('ManagerHomeView — dashboard shell', () => {
  it('renders a Home heading', async () => {
    await renderView();
    expect(screen.getByRole('heading', { name: /^home$/i })).toBeInTheDocument();
  });

  it('no longer mirrors the sidebar with tool cards', async () => {
    await renderView();
    expect(screen.queryByText('Exercise Configuration')).not.toBeInTheDocument();
    expect(screen.queryByText('Issue Reports')).not.toBeInTheDocument();
  });

  it('does not render header chrome (bell, View as User, logout live in the app shell)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: /notifications/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /view as user/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /log out/i })).not.toBeInTheDocument();
  });
});

describe('ManagerHomeView — engagement panels', () => {
  it('shows in-session-now count from /live', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/in session now/i)).toBeInTheDocument());
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText(/3 connected/i)).toBeInTheDocument();
  });

  it("shows today's active students, messages, and exercises done", async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText('4')).toBeInTheDocument());
    expect(screen.getByText('120')).toBeInTheDocument();
    expect(screen.getByText('7')).toBeInTheDocument();
  });

  it('computes class totals from /summary (students, sessions, messages)', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/class totals/i)).toBeInTheDocument());
    expect(screen.getByText('3')).toBeInTheDocument(); // 3 students
    expect(screen.getByText('8')).toBeInTheDocument(); // 5 + 3 sessions
    expect(screen.getByText('60')).toBeInTheDocument(); // 40 + 20 messages
  });

  it('navigates to Reporting when the class-totals panel is clicked', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/class totals/i)).toBeInTheDocument());
    await userEvent.click(screen.getByText(/class totals/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith('reporting');
  });

  it('quick actions navigate to the section landings', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /people & progress/i }));
    expect(mockNavigate).toHaveBeenCalledWith('people-progress');
  });
});
