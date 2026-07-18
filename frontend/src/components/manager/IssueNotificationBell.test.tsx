import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../../lib/auth', () => ({
  getToken: () => 'test-token',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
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

async function renderBell() {
  const { IssueNotificationBell } = await import('./IssueNotificationBell');
  return render(<IssueNotificationBell />);
}

describe('IssueNotificationBell', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockFetch.mockReset();
  });

  it('shows the unread count from the backend', async () => {
    mockFetch.mockReturnValue(makeResponse({ unread_count: 3 }));
    await renderBell();
    // Accessible name states the count in words (not colour/badge alone).
    const button = await screen.findByRole('button', { name: /notifications, 3 unread/i });
    // The visible badge shows the number and is aria-hidden to avoid a double read.
    const badge = button.querySelector('.issue-notification__badge');
    expect(badge?.textContent).toBe('3');
    expect(badge).toHaveAttribute('aria-hidden', 'true');
  });

  it('caps the badge at 9+ but keeps the exact count in the accessible name', async () => {
    mockFetch.mockReturnValue(makeResponse({ unread_count: 12 }));
    await renderBell();
    const button = await screen.findByRole('button', { name: /notifications, 12 unread/i });
    expect(button.querySelector('.issue-notification__badge')?.textContent).toBe('9+');
  });

  it('announces the empty state and renders no badge when there are no unread', async () => {
    mockFetch.mockReturnValue(makeResponse({ unread_count: 0 }));
    await renderBell();
    const button = await screen.findByRole('button', { name: /notifications, none unread/i });
    expect(button.querySelector('.issue-notification__badge')).toBeNull();
  });

  it('shows unread issue notifications and can dismiss one as read', async () => {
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

    await renderBell();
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

  it('navigates to issue-reports when a notification is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ unread_count: 1 }));
    mockFetch.mockReturnValueOnce(makeResponse([
      {
        id: 7,
        title: 'Stuck terminal',
        username: 'bob',
        exercise_title: null,
        read_at: null,
        created_at: '2026-05-16T12:00:00Z',
      },
    ]));

    await renderBell();
    await userEvent.click(await screen.findByRole('button', { name: /notifications.*1/i }));
    await userEvent.click(await screen.findByText('Stuck terminal'));
    expect(mockNavigate).toHaveBeenCalledWith('issue-reports');
  });
});
