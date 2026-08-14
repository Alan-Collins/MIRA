import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi, beforeEach } from 'vitest';

vi.mock('../../lib/auth', () => ({
  getToken: () => 'manager-token',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

import { SummarisationFailures } from './SummarisationFailures';

function ok(body: unknown): Promise<Response> {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) } as Response);
}

const ONE_FAILURE = {
  failures: [
    {
      conv_id: 'office_hours-abc',
      kind: 'student',
      username: 'alice',
      exercise_title: 'Loop tracing',
      ended_at: '2026-08-10T12:00:00+00:00',
      attempts: 2,
      error: 'RuntimeError: context length exceeded',
    },
  ],
};

describe('SummarisationFailures', () => {
  beforeEach(() => {
    mockFetch.mockReset();
  });

  it('renders nothing at all when no session is parked', async () => {
    mockFetch.mockImplementation(() => ok({ failures: [] }));
    const { container } = render(<SummarisationFailures />);
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it('shows who was affected and why it failed', async () => {
    mockFetch.mockImplementation(() => ok(ONE_FAILURE));
    render(<SummarisationFailures />);

    expect(await screen.findByText('alice')).toBeInTheDocument();
    expect(screen.getByText(/context length exceeded/)).toBeInTheDocument();
    expect(screen.getByText('Loop tracing')).toBeInTheDocument();
  });

  it('shows the attempt count, which is the evidence a retry is futile', async () => {
    mockFetch.mockImplementation(() => ok(ONE_FAILURE));
    render(<SummarisationFailures />);
    expect(await screen.findByText('2')).toBeInTheDocument();
  });

  it('names the session kind without underscores', async () => {
    mockFetch.mockImplementation(() =>
      ok({ failures: [{ ...ONE_FAILURE.failures[0], kind: 'ai_assisted_dev' }] })
    );
    render(<SummarisationFailures />);
    expect(await screen.findByText(/AI-assisted dev/i)).toBeInTheDocument();
    expect(screen.queryByText('ai_assisted_dev')).not.toBeInTheDocument();
  });

  it('explains that nothing retries on its own', async () => {
    mockFetch.mockImplementation(() => ok(ONE_FAILURE));
    render(<SummarisationFailures />);
    expect(await screen.findByText(/will not be retried automatically/i)).toBeInTheDocument();
  });

  it('retries one session and refreshes the queue', async () => {
    const user = userEvent.setup();
    let listed = ONE_FAILURE;
    mockFetch.mockImplementation((_url: string, opts?: RequestInit) => {
      if (opts?.method === 'POST') {
        listed = { failures: [] };
        return ok({ status: 'retrying' });
      }
      return ok(listed);
    });
    render(<SummarisationFailures />);

    await user.click(await screen.findByRole('button', { name: /retry/i }));

    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(
          ([url, opts]: any[]) =>
            url === '/manager/stats/summarisation-failures/office_hours-abc/retry' &&
            opts?.method === 'POST'
        )
      ).toBe(true);
    });
    await waitFor(() => expect(screen.queryByText('alice')).not.toBeInTheDocument());
  });

  it('surfaces a failed retry instead of silently dropping it', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((_url: string, opts?: RequestInit) => {
      if (opts?.method === 'POST') {
        return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) } as Response);
      }
      return ok(ONE_FAILURE);
    });
    render(<SummarisationFailures />);

    await user.click(await screen.findByRole('button', { name: /retry/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/could not/i);
  });
});
