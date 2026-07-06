import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, within, cleanup, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ModuleReviewPanel } from './ModuleReviewPanel';

// Flush the microtask/effect chain (fetch → setState → passive effect → fetch …) under
// fake timers without advancing the clock. Multiple act rounds let a setState-triggered
// effect fire and issue its own fetch before we assert.
async function settle(rounds = 5) {
  for (let i = 0; i < rounds; i += 1) {
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  }
}

async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

const MODULE = {
  id: 7,
  module_uid: 'module_abc',
  course_run_id: 1,
  slug: 'mod-1',
  title: 'Loops',
  position: 0,
  starts_at: null,
  ends_at: null,
  created_at: '2026-07-01T00:00:00Z',
  updated_at: '2026-07-01T00:00:00Z',
};

const HEADERS = () => ({ Authorization: 'Bearer x' });

type Body = unknown;

function jsonResponse(body: Body, status = 200): Promise<Response> {
  return Promise.resolve({
    ok: status < 400,
    status,
    json: () => Promise.resolve(body),
  } as Response);
}

function counts(overrides: Record<string, number> = {}) {
  return {
    high: 0,
    medium: 0,
    low: 0,
    open: 0,
    applied: 0,
    resolved: 0,
    accepted: 0,
    suppressed: 0,
    ...overrides,
  };
}

function review(id: number, over: Record<string, unknown> = {}) {
  return {
    id,
    review_uid: `rev_${id}`,
    course_run_id: 1,
    module_id: MODULE.id,
    status: 'complete',
    check_status: {},
    model: 'claude-x',
    error: null,
    triggered_by_user_id: 1,
    started_at: `2026-07-0${id}T10:00:00Z`,
    finished_at: `2026-07-0${id}T10:01:00Z`,
    created_at: `2026-07-0${id}T10:00:00Z`,
    counts: counts(),
    ...over,
  };
}

function finding(id: number, over: Record<string, unknown> = {}) {
  return {
    id,
    finding_uid: `find_${id}`,
    check_code: 'criterion_lint',
    source: 'deterministic',
    severity: 'high',
    title: `finding ${id}`,
    explanation: 'why',
    entity_refs: [],
    proposed_resolution: null,
    fix_kind: null,
    fix_payload: null,
    fingerprint: 'fp',
    state: 'open',
    applied_result: null,
    created_at: 'x',
    updated_at: 'x',
    ...over,
  };
}

function detail(id: number, over: Record<string, unknown> = {}) {
  return {
    ...review(id, over),
    findings: [],
    suppressed_count: 0,
    ...over,
  };
}

/** Route mockFetch by URL + method. Handlers are called with (url, init). */
function routeFetch(handlers: {
  history?: () => Promise<Response>;
  detail?: (id: number) => Promise<Response>;
  post?: () => Promise<Response>;
  del?: (id: number) => Promise<Response>;
}) {
  mockFetch.mockImplementation((url: string, init?: RequestInit) => {
    const method = (init?.method ?? 'GET').toUpperCase();
    const reviewMatch = url.match(/\/module-reviews\/(\d+)$/);
    if (url.endsWith('/reviews') && method === 'POST') {
      return handlers.post ? handlers.post() : jsonResponse(review(99), 202);
    }
    if (url.endsWith('/reviews') && method === 'GET') {
      return handlers.history ? handlers.history() : jsonResponse([]);
    }
    if (reviewMatch && method === 'DELETE') {
      return handlers.del ? handlers.del(Number(reviewMatch[1])) : jsonResponse(null, 204);
    }
    if (reviewMatch && method === 'GET') {
      return handlers.detail
        ? handlers.detail(Number(reviewMatch[1]))
        : jsonResponse(detail(Number(reviewMatch[1])));
    }
    return jsonResponse({}, 404);
  });
}

beforeEach(() => {
  mockFetch.mockReset();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('ModuleReviewPanel history', () => {
  it('renders reviews most-recent-first with severity + open/total counts', async () => {
    routeFetch({
      history: () =>
        jsonResponse([
          review(3, { counts: counts({ high: 2, medium: 1, low: 0, open: 3 }) }),
          review(2, { counts: counts({ high: 0, medium: 0, low: 1, open: 0 }) }),
        ]),
      // Auto-selecting the newest review folds its detail findings back into the badge,
      // so the detail must carry findings consistent with the history counts.
      detail: (id) =>
        jsonResponse(
          detail(id, {
            findings:
              id === 3
                ? [
                    finding(1, { severity: 'high', state: 'open' }),
                    finding(2, { severity: 'high', state: 'open' }),
                    finding(3, { severity: 'medium', state: 'open' }),
                  ]
                : [],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);

    await waitFor(() => expect(screen.getAllByTestId('review-card')).toHaveLength(2));
    const cards = screen.getAllByTestId('review-card');
    // Most recent (id 3) first.
    expect(cards[0]).toHaveTextContent('rev_3');
    expect(cards[1]).toHaveTextContent('rev_2');
    expect(cards[0]).toHaveTextContent('2 high');
    expect(cards[0]).toHaveTextContent('open 3');
    expect(cards[0]).toHaveTextContent('/ 3'); // total = high+medium+low
  });

  it('shows an empty state when there are no reviews', async () => {
    routeFetch({ history: () => jsonResponse([]) });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await waitFor(() => expect(screen.getByText(/no reviews yet/i)).toBeInTheDocument());
  });
});

describe('ModuleReviewPanel trigger', () => {
  it('202 inserts the returned review at the top and selects it', async () => {
    const started = review(50, { status: 'running', started_at: '2026-07-09T10:00:00Z' });
    routeFetch({
      history: () => jsonResponse([review(1)]),
      post: () => jsonResponse(started, 202),
      detail: (id) =>
        jsonResponse(detail(id, { status: id === 50 ? 'running' : 'complete' })),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await waitFor(() => expect(screen.getAllByTestId('review-card')).toHaveLength(1));

    await userEvent.click(screen.getByRole('button', { name: /run review/i }));

    await waitFor(() => expect(screen.getAllByTestId('review-card')).toHaveLength(2));
    const cards = screen.getAllByTestId('review-card');
    expect(cards[0]).toHaveTextContent('rev_50');
    // Selected → detail panel visible with the check chips.
    await waitFor(() =>
      expect(screen.getByTestId('check-chip-criterion_lint')).toBeInTheDocument(),
    );
  });

  it('409 shows an "already running" modal', async () => {
    routeFetch({
      history: () => jsonResponse([]),
      post: () => jsonResponse({ already_running: true, message: 'busy' }, 409),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await waitFor(() => expect(screen.getByText(/no reviews yet/i)).toBeInTheDocument());

    await userEvent.click(screen.getByRole('button', { name: /run review/i }));
    await waitFor(() =>
      expect(screen.getByRole('dialog', { name: /already running/i })).toBeInTheDocument(),
    );
  });
});

describe('ModuleReviewPanel detail chips', () => {
  it('renders one progress chip per check reflecting check_status', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            check_status: {
              criterion_lint: { status: 'succeeded' },
              exercise_evidence: { status: 'failed', error: 'boom' },
              date_window: { status: 'skipped' },
            },
            findings: [
              {
                id: 1,
                finding_uid: 'find_1',
                check_code: 'criterion_lint',
                source: 'deterministic',
                severity: 'high',
                title: 't',
                explanation: 'e',
                entity_refs: [],
                proposed_resolution: null,
                fix_kind: null,
                fix_payload: null,
                fingerprint: 'fp',
                state: 'open',
                applied_result: null,
                created_at: 'x',
                updated_at: 'x',
              },
            ],
            suppressed_count: 2,
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByTestId('review-card'));

    await waitFor(() =>
      expect(screen.getByTestId('check-chip-criterion_lint')).toHaveTextContent('✓'),
    );
    expect(screen.getByTestId('check-chip-exercise_evidence')).toHaveTextContent('✗');
    expect(screen.getByTestId('check-chip-date_window')).toHaveTextContent('—');
    // Unreported check defaults to pending.
    expect(screen.getByTestId('check-chip-orphan_criterion')).toHaveTextContent('…');
    // Placeholder findings summary (session 07 replaces it).
    const summary = screen.getByTestId('findings-summary');
    expect(summary).toHaveTextContent('1 high');
    expect(summary).toHaveTextContent('2 suppressed');
  });
});

describe('ModuleReviewPanel delete', () => {
  it('confirms then deletes and removes the card', async () => {
    const del = vi.fn(() => jsonResponse(null, 204));
    routeFetch({ history: () => jsonResponse([review(1), review(2)]), del });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await waitFor(() => expect(screen.getAllByTestId('review-card')).toHaveLength(2));

    const firstCard = screen.getAllByTestId('review-card')[0];
    await userEvent.click(within(firstCard).getByRole('button', { name: /open menu/i }));
    await userEvent.click(screen.getByRole('menuitem', { name: /delete/i }));
    await userEvent.click(screen.getByRole('button', { name: /confirm delete/i }));

    await waitFor(() => expect(screen.getAllByTestId('review-card')).toHaveLength(1));
    expect(del).toHaveBeenCalled();
  });

  it('surfaces a 409 (running) delete as an inline error', async () => {
    routeFetch({
      history: () => jsonResponse([review(1, { status: 'running' })]),
      del: () => jsonResponse({ detail: 'A running review cannot be deleted.' }, 409),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    const card = await screen.findByTestId('review-card');
    await userEvent.click(within(card).getByRole('button', { name: /open menu/i }));
    await userEvent.click(screen.getByRole('menuitem', { name: /delete/i }));
    await userEvent.click(screen.getByRole('button', { name: /confirm delete/i }));

    await waitFor(() =>
      expect(screen.getByText(/running review cannot be deleted/i)).toBeInTheDocument(),
    );
    // Card is still present (not removed on failure).
    expect(screen.getAllByTestId('review-card')).toHaveLength(1);
  });
});

describe('ModuleReviewPanel polling', () => {
  it('polls a running review every 2.5s and stops once it completes', async () => {
    vi.useFakeTimers();
    let detailCalls = 0;
    // First two detail responses: still running; third: complete.
    routeFetch({
      history: () => jsonResponse([review(5, { status: 'running' })]),
      detail: () => {
        detailCalls += 1;
        const done = detailCalls >= 3;
        return jsonResponse(
          detail(5, {
            status: done ? 'complete' : 'running',
            finished_at: done ? '2026-07-05T10:01:00Z' : null,
          }),
        );
      },
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);

    // Auto-selects the running review and fetches detail once immediately.
    await settle();
    expect(detailCalls).toBe(1);

    await tick(2500); // poll #1 (still running)
    expect(detailCalls).toBe(2);

    await tick(2500); // poll #2 → complete, clears interval
    expect(detailCalls).toBe(3);

    await tick(5000); // no further polling
    expect(detailCalls).toBe(3);
  });

  it('stops polling when unmounted', async () => {
    vi.useFakeTimers();
    let detailCalls = 0;
    routeFetch({
      history: () => jsonResponse([review(5, { status: 'running' })]),
      detail: () => {
        detailCalls += 1;
        return jsonResponse(detail(5, { status: 'running' }));
      },
    });
    const { unmount } = render(
      <ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />,
    );
    await settle();
    expect(detailCalls).toBe(1);
    await tick(2500);
    expect(detailCalls).toBe(2);

    unmount();
    await tick(10000);
    expect(detailCalls).toBe(2);
  });

  it('reloads history and cancels polling when the module changes', async () => {
    vi.useFakeTimers();
    let historyCalls = 0;
    let detailCalls = 0;
    // Module 7 has a running review; module 8 (after the switch) has a completed one,
    // so any continued polling can only come from module 7's stale interval.
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/reviews') && method === 'GET') {
        historyCalls += 1;
        const running = url.includes('/modules/7/');
        return jsonResponse([
          review(running ? 5 : 6, { status: running ? 'running' : 'complete' }),
        ]);
      }
      if (url.match(/\/module-reviews\/(\d+)$/) && method === 'GET') {
        detailCalls += 1;
        const id = Number(url.match(/\/module-reviews\/(\d+)$/)![1]);
        return jsonResponse(detail(id, { status: id === 5 ? 'running' : 'complete' }));
      }
      return jsonResponse({}, 404);
    });
    const { rerender } = render(
      <ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />,
    );
    await settle();
    expect(historyCalls).toBe(1);
    await tick(2500);
    expect(detailCalls).toBe(2);

    const callsBefore = detailCalls;
    rerender(
      <ModuleReviewPanel
        runSlug="run-1"
        module={{ ...MODULE, id: 8, slug: 'mod-2', title: 'Recursion' }}
        headers={HEADERS}
      />,
    );
    await settle();
    expect(historyCalls).toBe(2); // reloaded for the new module

    // The old running review is no longer selected → the interval from the first
    // module must not keep polling.
    await tick(5000);
    expect(detailCalls).toBe(callsBefore + 1); // only the new module's auto-select fetch
  });
});
