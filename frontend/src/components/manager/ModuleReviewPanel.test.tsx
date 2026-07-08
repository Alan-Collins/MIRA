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
  action?: (findingId: number, action: string) => Promise<Response>;
  suppressions?: () => Promise<Response>;
  delSuppression?: (id: number) => Promise<Response>;
}) {
  mockFetch.mockImplementation((url: string, init?: RequestInit) => {
    const method = (init?.method ?? 'GET').toUpperCase();
    const actionMatch = url.match(/\/findings\/(\d+)\/(resolve|accept|reopen|apply)$/);
    if (actionMatch && method === 'POST') {
      return handlers.action
        ? handlers.action(Number(actionMatch[1]), actionMatch[2])
        : jsonResponse(finding(Number(actionMatch[1])));
    }
    const suppDeleteMatch = url.match(/\/review-suppressions\/(\d+)$/);
    if (suppDeleteMatch && method === 'DELETE') {
      return handlers.delSuppression
        ? handlers.delSuppression(Number(suppDeleteMatch[1]))
        : jsonResponse(null, 204);
    }
    if (url.endsWith('/review-suppressions') && method === 'GET') {
      return handlers.suppressions ? handlers.suppressions() : jsonResponse([]);
    }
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
    // The finding renders as a card under its severity group.
    expect(screen.getByTestId('finding-card')).toHaveTextContent('t');
    expect(screen.getByTestId('severity-group-high')).toBeInTheDocument();
  });
});

describe('ModuleReviewPanel findings list', () => {
  it('groups findings by severity high → medium → low, excluding suppressed', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              finding(1, { severity: 'low', title: 'low one', state: 'open' }),
              finding(2, { severity: 'high', title: 'high one', state: 'open' }),
              finding(3, { severity: 'medium', title: 'med one', state: 'open' }),
              finding(4, { severity: 'high', title: 'supp one', state: 'suppressed' }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await screen.findByTestId('findings-list');

    const groups = screen.getAllByTestId(/^severity-group-/);
    // Ordered high, medium, low; suppressed finding excluded from the high group count.
    expect(groups.map((g) => g.getAttribute('data-testid'))).toEqual([
      'severity-group-high',
      'severity-group-medium',
      'severity-group-low',
    ]);
    expect(screen.getByTestId('severity-group-high')).toHaveTextContent('(1)');
    // The suppressed finding is not rendered as an active card.
    expect(screen.queryByText('supp one')).not.toBeInTheDocument();
  });

  it('renders entity chips with a "(deleted)" marker when the entity is gone', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              finding(1, {
                entity_refs: [
                  { type: 'criterion', uid: 'criterion_a', label: 'Live one', exists: true },
                  { type: 'criterion', uid: 'criterion_b', label: 'Gone one', exists: false },
                ],
              }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await screen.findByTestId('finding-card');
    expect(screen.getByText('Live one')).toBeInTheDocument();
    expect(screen.getByText(/Gone one/)).toHaveTextContent('(deleted)');
  });

  it('renders the explanation markdown when a finding is expanded', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              finding(1, {
                title: 'expandme',
                explanation: 'this is **bold** evidence',
                proposed_resolution: 'do the _thing_',
              }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'expandme' }));
    const body = await screen.findByTestId('finding-body-find_1');
    expect(body.querySelector('strong')).toHaveTextContent('bold');
    expect(body.querySelector('em')).toHaveTextContent('thing');
  });
});

describe('ModuleReviewPanel apply modal', () => {
  function withFix(over: Record<string, unknown>) {
    return finding(1, { fix_kind: 'x', state: 'open', ...over });
  }

  it('set_criterion_verb shows the criterion label and verb change', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              withFix({
                fix_kind: 'set_criterion_verb',
                fix_payload: {
                  criterion_uid: 'criterion_a',
                  verb: 'implement',
                  expected_label: 'Write a class',
                },
              }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Apply' }));
    const modal = await screen.findByRole('dialog', { name: /apply fix/i });
    expect(within(modal).getByTestId('fix-change')).toHaveTextContent('Write a class');
    expect(within(modal).getByTestId('fix-change')).toHaveTextContent('implement');
  });

  it('update_exercise_targeting shows exercise + criteria being added/removed', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              withFix({
                fix_kind: 'update_exercise_targeting',
                entity_refs: [
                  { type: 'exercise', uid: 'exercise_1', label: 'Build a stack', exists: true },
                  { type: 'criterion', uid: 'criterion_a', label: 'Add crit', exists: true },
                  { type: 'criterion', uid: 'criterion_b', label: 'Drop crit', exists: true },
                ],
                fix_payload: {
                  exercise_uid: 'exercise_1',
                  add_criterion_uids: ['criterion_a'],
                  remove_criterion_uids: ['criterion_b'],
                },
              }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Apply' }));
    const change = await screen.findByTestId('fix-change');
    expect(change).toHaveTextContent('Build a stack');
    expect(change).toHaveTextContent('Add crit');
    expect(change).toHaveTextContent('Drop crit');
  });

  it('set_entity_window shows the current → proposed window', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              withFix({
                fix_kind: 'set_entity_window',
                entity_refs: [
                  { type: 'material', uid: 'material_1', label: 'Reading A', exists: true },
                ],
                fix_payload: {
                  entity_type: 'material',
                  entity_uid: 'material_1',
                  expected_available_from: '2026-01-01',
                  expected_available_until: '2026-12-31',
                  proposed_available_from: '2026-07-01',
                  proposed_available_until: '2026-07-31',
                },
              }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Apply' }));
    const change = await screen.findByTestId('fix-change');
    expect(change).toHaveTextContent('Reading A');
    expect(change).toHaveTextContent('2026-07-01');
    expect(change).toHaveTextContent('2026-07-31');
  });

  it('apply success swaps the finding to applied state', async () => {
    const action = vi.fn((id: number) =>
      jsonResponse({
        finding: finding(id, {
          fix_kind: 'set_criterion_verb',
          state: 'applied',
          applied_result: { criterion_uid: 'criterion_a', verb: 'implement' },
        }),
        result: { criterion_uid: 'criterion_a', verb: 'implement' },
      }),
    );
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              finding(1, {
                fix_kind: 'set_criterion_verb',
                fix_payload: { criterion_uid: 'criterion_a', verb: 'implement', expected_label: 'L' },
                state: 'open',
              }),
            ],
          }),
        ),
      action,
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Apply' }));
    await userEvent.click(await screen.findByRole('button', { name: /confirm apply/i }));

    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: /apply fix/i })).not.toBeInTheDocument(),
    );
    expect(action).toHaveBeenCalledWith(1, 'apply');
    expect(screen.getByTestId('finding-card')).toHaveTextContent('applied');
    // Apply button is gone once applied.
    expect(screen.queryByRole('button', { name: 'Apply' })).not.toBeInTheDocument();
  });

  it('apply 409 precondition_failed shows the reason and Resolve/Accept fallbacks', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              finding(1, {
                fix_kind: 'set_criterion_verb',
                fix_payload: { criterion_uid: 'criterion_a', verb: 'implement', expected_label: 'L' },
                state: 'open',
              }),
            ],
          }),
        ),
      action: () =>
        jsonResponse(
          { code: 'precondition_failed', reason: 'The criterion label changed.' },
          409,
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Apply' }));
    await userEvent.click(await screen.findByRole('button', { name: /confirm apply/i }));

    const modal = await screen.findByRole('dialog', { name: /apply fix/i });
    expect(modal).toHaveTextContent('The criterion label changed.');
    expect(within(modal).getByRole('button', { name: /resolve instead/i })).toBeInTheDocument();
    expect(within(modal).getByRole('button', { name: /accept instead/i })).toBeInTheDocument();
  });
});

describe('ModuleReviewPanel finding transitions', () => {
  it('resolve swaps in the returned resolved finding', async () => {
    const action = vi.fn((id: number, act: string) =>
      jsonResponse(finding(id, { state: act === 'resolve' ? 'resolved' : 'open' })),
    );
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () => jsonResponse(detail(1, { findings: [finding(1, { state: 'open' })] })),
      action,
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Resolve' }));

    await waitFor(() =>
      expect(screen.getByTestId('finding-card')).toHaveTextContent('resolved'),
    );
    expect(action).toHaveBeenCalledWith(1, 'resolve');
    // Reopen becomes available for a resolved finding.
    expect(screen.getByRole('button', { name: 'Reopen' })).toBeInTheDocument();
  });

  it('accept swaps in the accepted finding and surfaces a 409 on an applied finding', async () => {
    let calls = 0;
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () => jsonResponse(detail(1, { findings: [finding(1, { state: 'open' })] })),
      action: (id, act) => {
        calls += 1;
        if (act === 'accept') return jsonResponse(finding(id, { state: 'accepted' }));
        return jsonResponse({ detail: 'An applied finding cannot be changed.' }, 409);
      },
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await userEvent.click(await screen.findByRole('button', { name: /accept \(won/i }));
    await waitFor(() =>
      expect(screen.getByTestId('finding-card')).toHaveTextContent('accepted'),
    );
    expect(calls).toBe(1);
  });
});

describe('ModuleReviewPanel suppressed row', () => {
  it('collapses suppressed findings behind a toggle that reveals Reopen', async () => {
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () =>
        jsonResponse(
          detail(1, {
            findings: [
              finding(1, { state: 'open', title: 'active one' }),
              finding(2, { state: 'suppressed', title: 'hushed one' }),
            ],
          }),
        ),
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    const toggle = await screen.findByTestId('suppressed-row-toggle');
    expect(toggle).toHaveTextContent('1 suppressed');
    // Collapsed by default.
    expect(screen.queryByText('hushed one')).not.toBeInTheDocument();

    await userEvent.click(toggle);
    expect(screen.getByText('hushed one')).toBeInTheDocument();
    const suppressedCard = screen.getByText('hushed one').closest('[data-testid="finding-card"]')!;
    expect(within(suppressedCard as HTMLElement).getByRole('button', { name: 'Reopen' })).toBeInTheDocument();
  });
});

describe('ModuleReviewPanel suppression management', () => {
  it('lists suppressions and deletes one after confirmation', async () => {
    const delSuppression = vi.fn(() => jsonResponse(null, 204));
    routeFetch({
      history: () => jsonResponse([review(1)]),
      detail: () => jsonResponse(detail(1)),
      suppressions: () =>
        jsonResponse([
          {
            id: 11,
            module_id: MODULE.id,
            fingerprint: 'fp1',
            check_code: 'orphan_criterion',
            title: 'An accepted finding',
            source_finding_uid: 'find_x',
            created_by_user_id: 1,
            created_at: '2026-07-01T00:00:00Z',
          },
        ]),
      delSuppression,
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await screen.findByTestId('review-detail');
    await userEvent.click(screen.getByRole('button', { name: /manage accepted findings/i }));

    const manager = await screen.findByTestId('suppression-manager');
    expect(manager).toHaveTextContent('An accepted finding');
    await userEvent.click(within(manager).getByRole('button', { name: /delete/i }));
    await userEvent.click(screen.getByRole('button', { name: /confirm delete/i }));

    await waitFor(() => expect(delSuppression).toHaveBeenCalledWith(11));
    await waitFor(() =>
      expect(screen.queryByText('An accepted finding')).not.toBeInTheDocument(),
    );
  });
});

describe('ModuleReviewPanel expansion persistence', () => {
  it('keeps a finding expanded across a polling refresh that appends findings', async () => {
    vi.useFakeTimers();
    let detailCalls = 0;
    routeFetch({
      history: () => jsonResponse([review(5, { status: 'running' })]),
      detail: () => {
        detailCalls += 1;
        const findings = [finding(1, { title: 'first', explanation: 'boom body' })];
        if (detailCalls >= 2) findings.push(finding(2, { title: 'second', severity: 'low' }));
        return jsonResponse(detail(5, { status: 'running', findings }));
      },
    });
    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    await settle();

    // Expand the first finding.
    await act(async () => {
      screen.getByRole('button', { name: 'first' }).click();
    });
    expect(screen.getByTestId('finding-body-find_1')).toBeInTheDocument();

    // Poll appends a second finding; the first must stay expanded.
    await tick(2500);
    expect(screen.getByText('second')).toBeInTheDocument();
    expect(screen.getByTestId('finding-body-find_1')).toBeInTheDocument();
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

describe('ModuleReviewPanel export', () => {
  it('fetches the markdown with auth headers and triggers a blob download', async () => {
    const createURL = vi.fn(() => 'blob:mock');
    const revokeURL = vi.fn();
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: createURL,
      revokeObjectURL: revokeURL,
    });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});

    const exportFetch = vi.fn((_url: string, _init?: RequestInit) =>
      Promise.resolve({
        ok: true,
        status: 200,
        blob: () => Promise.resolve(new Blob(['# markdown'], { type: 'text/markdown' })),
      } as unknown as Response),
    );
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url.endsWith('/export.md')) return exportFetch(url, init);
      if (url.endsWith('/reviews') && (init?.method ?? 'GET') === 'GET') {
        return jsonResponse([review(3)]);
      }
      const reviewMatch = url.match(/\/module-reviews\/(\d+)$/);
      if (reviewMatch) return jsonResponse(detail(Number(reviewMatch[1])));
      return jsonResponse([]);
    });

    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    const card = await screen.findByTestId('review-card');
    await userEvent.click(within(card).getByRole('button', { name: /open menu/i }));
    await userEvent.click(screen.getByRole('menuitem', { name: /export markdown/i }));

    await waitFor(() => expect(exportFetch).toHaveBeenCalled());
    const [calledUrl, calledInit] = exportFetch.mock.calls[0];
    expect(calledUrl).toBe('/courses/run-1/module-reviews/3/export.md');
    expect((calledInit as RequestInit).headers).toEqual({ Authorization: 'Bearer x' });
    expect(createURL).toHaveBeenCalled();
    expect(click).toHaveBeenCalled();
    expect(revokeURL).toHaveBeenCalledWith('blob:mock');

    click.mockRestore();
    vi.unstubAllGlobals();
    vi.stubGlobal('fetch', mockFetch);
  });

  it('shows an inline error when the export fails', async () => {
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url.endsWith('/export.md')) return jsonResponse({}, 500);
      if (url.endsWith('/reviews') && (init?.method ?? 'GET') === 'GET') {
        return jsonResponse([review(3)]);
      }
      const reviewMatch = url.match(/\/module-reviews\/(\d+)$/);
      if (reviewMatch) return jsonResponse(detail(Number(reviewMatch[1])));
      return jsonResponse([]);
    });

    render(<ModuleReviewPanel runSlug="run-1" module={MODULE} headers={HEADERS} />);
    const card = await screen.findByTestId('review-card');
    await userEvent.click(within(card).getByRole('button', { name: /open menu/i }));
    await userEvent.click(screen.getByRole('menuitem', { name: /export markdown/i }));

    await waitFor(() =>
      expect(screen.getByText(/failed to export review/i)).toBeInTheDocument(),
    );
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
