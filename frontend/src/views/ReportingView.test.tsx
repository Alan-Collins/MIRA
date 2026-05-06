import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'manager-token' }));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({ ok, status: ok ? 200 : 401, json: () => Promise.resolve(body) } as Response);
}

const SUMMARY_RESPONSE = {
  by_kind: [
    { kind: 'student', session_count: 3, message_count: 10 },
    { kind: 'pair_coder', session_count: 1, message_count: 4 },
  ],
  by_user: [
    { user_id: '2', total_sessions: 3, total_messages: 12, last_active: '2024-03-01T10:00:00Z', input_tokens: 1000, output_tokens: 500, cache_read_tokens: 200 },
    { user_id: '3', total_sessions: 1, total_messages: 2, last_active: '2024-02-15T08:00:00Z', input_tokens: 300, output_tokens: 150, cache_read_tokens: 0 },
  ],
};

const USERS_RESPONSE = [
  { id: 2, username: 'alice', role: 'user', created_at: '2024-01-01T00:00:00Z' },
  { id: 3, username: 'bob', role: 'user', created_at: '2024-01-02T00:00:00Z' },
];

const USER_DETAIL_RESPONSE = {
  user_id: '2',
  total_sessions: 3,
  total_messages: 12,
  first_active: '2024-01-10T09:00:00Z',
  last_active: '2024-03-01T10:00:00Z',
  sessions: [
    { conv_id: 'student-1', kind: 'student', created_at: '2024-01-10T09:00:00Z', message_count: 6 },
    { conv_id: 'student-2', kind: 'student', created_at: '2024-02-01T09:00:00Z', message_count: 4 },
    { conv_id: 'pair-1', kind: 'pair_coder', created_at: '2024-03-01T09:00:00Z', message_count: 2 },
  ],
};

async function renderView() {
  vi.resetModules();
  const { ReportingView } = await import('./ReportingView');
  return render(<ReportingView />);
}

describe('ReportingView — summary table', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches GET /manager/stats/summary and /manager/users on mount', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/manager/stats/summary', expect.anything());
      expect(mockFetch).toHaveBeenCalledWith('/manager/users', expect.anything());
    });
  });

  it('renders per-kind session counts', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('student')).toBeInTheDocument());
    expect(screen.getByText('pair_coder')).toBeInTheDocument();
  });

  it('renders per-user rows with username, session count, message count', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('alice')).toBeInTheDocument());
    expect(screen.getByText('bob')).toBeInTheDocument();
  });
});

describe('ReportingView — user detail drill-down', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows session list after clicking a user row', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      if (url === '/manager/stats/user/2') return makeResponse(USER_DETAIL_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => screen.getByText('alice'));

    await userEvent.click(screen.getByText('alice'));

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith('/manager/stats/user/2', expect.anything())
    );
    await waitFor(() => expect(screen.getByText('student-1')).toBeInTheDocument());
    expect(screen.getByText('pair-1')).toBeInTheDocument();
  });

  it('shows message count per session in detail view', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      if (url === '/manager/stats/user/2') return makeResponse(USER_DETAIL_RESPONSE);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => screen.getByText('alice'));
    await userEvent.click(screen.getByText('alice'));
    await waitFor(() => screen.getByText('student-1'));
    expect(screen.getByText('6')).toBeInTheDocument();
  });
});
