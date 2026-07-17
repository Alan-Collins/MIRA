import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'test-token', authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init) }));
vi.mock('../components/manager/EvidenceModal', () => ({
  EvidenceModal: ({ convId, onClose }: { convId: string; onClose: () => void }) => (
    <div role="dialog" aria-label="Evidence">
      <span>Evidence for {convId}</span>
      <button onClick={onClose}>Close</button>
    </div>
  ),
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

const REPORTS = [
  {
    id: 2,
    user_id: 'alice',
    username: 'alice',
    exercise_id: 11,
    exercise_title: 'Recursion Rescue',
    conv_id: 'pair-issue-2',
    topic_uid: null,
    title: 'Runtime error',
    description: 'The code runner output was confusing.',
    read_at: null,
    created_at: '2026-05-16T12:00:00Z',
  },
  {
    id: 1,
    user_id: 'bob',
    username: 'bob',
    exercise_id: 12,
    exercise_title: 'Office Hours',
    conv_id: null,
    topic_uid: 'loops',
    title: 'Prompt unclear',
    description: null,
    read_at: '2026-05-16T13:00:00Z',
    created_at: '2026-05-15T12:00:00Z',
  },
];

async function renderView() {
  vi.resetModules();
  const { IssueReportsView } = await import('./IssueReportsView');
  return render(<IssueReportsView />);
}

describe('IssueReportsView', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders reports newest first with title and username', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(REPORTS));
    await renderView();
    expect(await screen.findByText('Runtime error')).toBeInTheDocument();
    expect(screen.getByText('alice')).toBeInTheDocument();
    expect(screen.getByText('Prompt unclear')).toBeInTheDocument();
    const cards = screen.getAllByRole('button', { name: /issue report/i });
    expect(cards[0]).toHaveTextContent('Runtime error');
  });

  it('expands a report, marks it read, and can mark it unread', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(REPORTS));
    await renderView();
    await user.click(await screen.findByRole('button', { name: /issue report runtime error/i }));

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        '/manager/issue-reports/2',
        expect.objectContaining({
          method: 'PATCH',
          body: JSON.stringify({ read: true }),
        }),
      ),
    );
    expect(screen.getByText('The code runner output was confusing.')).toBeInTheDocument();

    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ...REPORTS[0], read_at: null }));
    await user.click(screen.getByRole('button', { name: /mark unread/i }));
    expect(mockFetch).toHaveBeenCalledWith(
      '/manager/issue-reports/2',
      expect.objectContaining({
        method: 'PATCH',
        body: JSON.stringify({ read: false }),
      }),
    );
  });

  it('opens evidence modal for reports with a session link', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(REPORTS));
    await renderView();
    await user.click(await screen.findByRole('button', { name: /issue report runtime error/i }));
    await user.click(screen.getByRole('button', { name: /view session/i }));
    expect(screen.getByRole('dialog', { name: /evidence/i })).toHaveTextContent('pair-issue-2');
  });

  it('disables View session when there is no linked session', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(REPORTS));
    await renderView();
    await user.click(await screen.findByRole('button', { name: /issue report prompt unclear/i }));
    expect(screen.getByRole('button', { name: /view session/i })).toBeDisabled();
  });
});
