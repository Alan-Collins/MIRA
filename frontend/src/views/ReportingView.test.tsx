import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'manager-token' }));

// Keep heavy/charting children out of the ReportingView unit tests.
vi.mock('../components/manager/MasteryGrid', () => ({
  MasteryGrid: ({ moduleId }: { moduleId?: number | 'all' }) => (
    <div data-testid="mastery-grid">module:{String(moduleId)}</div>
  ),
}));
vi.mock('../components/manager/MasteryTrendChart', () => ({
  MasteryTrendChart: () => <div data-testid="mastery-trend" />,
}));
vi.mock('../components/manager/SpendBreakdown', () => ({
  SpendBreakdown: () => <div data-testid="spend-breakdown" />,
}));
vi.mock('../components/manager/SpendTrendChart', () => ({
  SpendTrendChart: () => <div data-testid="spend-trend" />,
}));
vi.mock('../components/charts/HourlyActiveBar', () => ({
  HourlyActiveBar: () => <div data-testid="hourly-active" />,
}));
vi.mock('../components/charts/ActivityTrendChart', () => ({
  ActivityTrendChart: ({ dataKey, data }: { dataKey: string; data: unknown[] | null }) => (
    <div data-testid={`activity-${dataKey}`}>points:{data === null ? 'null' : data.length}</div>
  ),
}));
vi.mock('../components/manager/EvidenceModal', () => ({
  EvidenceModal: ({ convId, pager }: { convId: string; pager?: { position: number; total: number; label?: string | null; onNext: () => void } }) => (
    <div data-testid="evidence-modal">
      {convId}
      {pager && (
        <>
          <span data-testid="pager-position">{pager.position} of {pager.total}</span>
          <span data-testid="pager-label">{pager.label}</span>
          <button onClick={pager.onNext}>mock-next</button>
        </>
      )}
    </div>
  ),
}));

import { ReportingView } from './ReportingView';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function json(body: unknown) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) } as Response);
}

const OVERVIEW = {
  totals: { session_count: 6, student_count: 2, exercise_count: 2 },
  headline: {
    students_needing_attention: 1,
    never_assessed_students: 0,
    open_misconceptions: 2,
    objectives_with_regressions: 0,
    exercises_mostly_none_demonstrated: 1,
    hidden_tests_passed_without_demonstration: 1,
  },
  objectives: {
    status_by_student: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        // `user_id` carries the *username* here, matching what
        // analytics_service.py actually emits for these rows.
        user_id: 'alice',
        username: 'alice',
        preferred_name: 'Alice',
        current_status: 'misconception',
        progress: { status: 'partial', mastered: 1, total: 2 },
        open_misconception_count: 1,
        statuses: ['partial', 'misconception'],
        regressed: false,
        trend: 'declining',
        evidence_link: 'mira://evidence?conv_id=conv-a&user_id=2&tab=transcript',
      },
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        user_id: 'bob',
        username: 'bob',
        preferred_name: 'Bob',
        current_status: 'mastered',
        progress: { status: 'mastered', mastered: 2, total: 2 },
        open_misconception_count: 0,
        statuses: ['mastered'],
        regressed: false,
        trend: 'improving',
        evidence_link: null,
      },
    ],
    mastery_distribution: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        student_count: 2,
        mastered_count: 1,
        partial_count: 1,
        struggling_count: 0,
        not_observed_count: 0,
        misconception_count: 1,
        rosters: {
          students: [
            { user_id: 'alice', username: 'alice', preferred_name: 'Alice', detail: 'mastered', evidence_link: 'mira://evidence?conv_id=conv-a&user_id=2&tab=transcript' },
            { user_id: 'bob', username: 'bob', preferred_name: 'Bob', detail: 'misconception', evidence_link: 'mira://evidence?conv_id=conv-b&user_id=3&tab=transcript' },
          ],
          mastered: [
            { user_id: 'alice', username: 'alice', preferred_name: 'Alice', detail: 'mastered', evidence_link: 'mira://evidence?conv_id=conv-a&user_id=2&tab=transcript' },
          ],
          misconception: [
            { user_id: 'bob', username: 'bob', preferred_name: 'Bob', detail: 'misconception', evidence_link: 'mira://evidence?conv_id=conv-b&user_id=3&tab=transcript' },
          ],
        },
      },
    ],
    misconception_frequency: [
      { objective_id: 21, objective_slug: 'tuple-mutability', objective_label: 'Tuple mutability', event_count: 3, open_count: 2, resolved_count: 1, student_count: 1, evidence_link: null },
    ],
    misconception_statements: [
      {
        objective_id: null,
        objective_slug: null,
        objective_label: null,
        interpretation: 'thinks print returns a string',
        occurrence_count: 2,
        open_count: 1,
        student_count: 2,
        first_seen: '2027-02-01T00:00:00Z',
        last_seen: '2027-02-02T00:00:00Z',
      },
    ],
    unparented_misconceptions: {
      event_count: 2,
      open_count: 1,
      resolved_count: 1,
      student_count: 2,
      evidence_link: null,
    },
    regressions: [],
    assignment_gaps: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        assignment_id: 7,
        assignment_slug: 'ispcr',
        assignment_title: 'In-silico PCR',
        due_at: '2027-01-01T00:00:00Z',
        date_gate: 'after_due',
        gap_student_count: 2,
        students: [],
      },
    ],
  },
};

const AUTHORING = {
  criterion_bottlenecks: [
    {
      criterion_id: 5, criterion_label: 'knows immutability', objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability', exercise_count: 1, student_count: 3, mastered_count: 1,
      partial_count: 0, none_count: 2, misconception_count: 0, none_rate: 2 / 3,
    },
  ],
  coverage_gaps: [
    { criterion_id: 6, criterion_label: 'knows lists', objective_slug: 'tuple-mutability', objective_label: 'Tuple mutability', reason: 'untargeted' },
  ],
};

/** One exercise row, enough for the engagement panel and the history picker. */
const FUNNEL_ROW = {
  exercise_id: 30, exercise_title: 'Tuple Sorter', exercise_slug: 'tuple-sorter', kind: 'pair_coding',
  module_id: null, visible: true, visibility_reason: 'visible',
  eligible_count: 2, started_count: 1, not_started_count: 1, in_progress_count: 0,
  marked_done_count: 0, completion_applicable: true, completed_count: 1, restarted_count: 0,
  not_finished_count: 0, assessed_count: 1, demonstration_applicable: true,
  demonstrated_all_count: 1, demonstrated_some_count: 0, demonstrated_none_count: 0,
  misconception_count: 0, mentor_help_count: 0, tests_passed_count: 0,
  passed_without_demonstration_count: 0, session_count: 1, median_minutes: 5, median_turns: 4,
  popup_session_count: 0, popup_user_count: 0, criteria: [], rosters: {},
};

const EXERCISE_HISTORY = {
  exercise_id: 30,
  exercise_title: 'Tuple Sorter',
  targeted_criteria_count: 1,
  items: [
    {
      conv_id: 'conv-a',
      kind: 'pair_coder',
      title: 'Tuple Sorter',
      user_id: 'alice',
      username: 'alice',
      preferred_name: 'Alice',
      exercise_id: 30,
      exercise_title: 'Tuple Sorter',
      created_at: '2027-02-01T00:00:00Z',
      last_message_at: '2027-02-01T01:00:00Z',
      archived: false,
      targeted_criteria_count: 1,
      mastery_counts: { mastered: 1, partial: 0, struggling: 0, not_observed: 0 },
      mastery_rollup: 'all',
      misconception_count: 0,
    },
  ],
};

const SUMMARY = {
  by_kind: [{ kind: 'student', session_count: 3, message_count: 10 }],
  by_user: [
    {
      user_id: '2',
      total_sessions: 3,
      total_messages: 12,
      last_active: '2024-03-01T10:00:00Z',
      input_tokens: 1000,
      output_tokens: 500,
      cache_read_tokens: 200,
      cache_creation_tokens: 50,
      effective_input_tokens: 1083,
      estimated_spend_usd: 2.5,
      cache_hit_rate: 0.16,
    },
  ],
  manager_activities: {
    input_tokens: 100,
    output_tokens: 50,
    cache_read_tokens: 0,
    cache_creation_tokens: 0,
    effective_input_tokens: 100,
    estimated_spend_usd: 0.25,
  },
};

const USERS = [
  { id: 2, username: 'alice', role: 'user', created_at: '2024-01-01T00:00:00Z' },
  { id: 3, username: 'bob', role: 'user', created_at: '2024-01-01T00:00:00Z' },
];

function route(url: string) {
  if (url === '/courses') return json([]);
  if (url.includes('/modules')) return json([]);
  if (url === '/manager/users') return json(USERS);
  if (url.startsWith('/manager/analytics/overview')) return json(OVERVIEW);
  if (url.startsWith('/manager/analytics/assisted-mastery'))
    return json({ capped: [], by_objective: [], by_student: [] });
  if (url.startsWith('/manager/analytics/mastery-trend'))
    return json({ points: [], possible_pairs: 0 });
  if (url.startsWith('/manager/analytics/needs-attention'))
    return json({
      students: [
        {
          user_id: 'bob',
          username: 'bob',
          preferred_name: 'Bob',
          struggling_count: 1,
          open_misconception_count: 1,
          regression_count: 0,
          capped_count: 0,
          not_finished_count: 1,
          popup_count: 0,
          standalone_count: 0,
          last_active: '2027-02-01T00:00:00Z',
          inactive: false,
          progress: { mastered: 1, total: 4 },
          never_assessed: false,
          flagged: true,
          objectives: [],
        },
      ],
    });
  if (url.startsWith('/manager/analytics/engagement'))
    return json({ at: '2026-08-18T12:00:00Z', funnel: [FUNNEL_ROW] });
  if (url === '/manager/analytics/system-health')
    return json({ pipelines: [], failures: [], retry_burden: [] });
  if (url === '/manager/analytics/reply-delays')
    return json({
      total: 0, within_cache_window: 0, within_cache_window_pct: null,
      cache_window_seconds: 300, bins: [], by_kind: [],
    });
  if (url === '/manager/analytics/responsiveness') return json({ measurements: [], events: [] });
  if (url.startsWith('/manager/analytics/debug/objectives/'))
    return json({
      objective: { id: 21, slug: 'tuple-mutability' },
      state: { user_id: 2, current_status: 'misconception' },
      evidence_events: [],
    });
  if (url === '/manager/analytics/mastery-grid') return json({ modules: [] });
  if (url.startsWith('/manager/analytics/authoring-insights')) return json(AUTHORING);
  if (url.includes('/exercise-history')) return json(EXERCISE_HISTORY);
  if (url === '/manager/stats/summary') return json(SUMMARY);
  if (url === '/manager/stats/hourly-active') return json([]);
  if (url === '/manager/stats/spend-breakdown') return json({ categories: [] });
  if (url.startsWith('/manager/stats/spend-trend')) return json([]);
  if (url.startsWith('/manager/stats/activity-trend'))
    return json([
      { date: '2026-05-01', active_users: 4, sessions_engaged: 6, messages: 41 },
      { date: '2026-05-02', active_users: 0, sessions_engaged: 0, messages: 0 },
    ]);
  if (url.startsWith('/manager/stats/user/')) return json({ user_id: '2', sessions: [] });
  if (url === '/exercises/custom-report') return json([]);
  return json({});
}

async function renderView() {
  render(<ReportingView />);
  // Wait for the default Overview section to resolve.
  await screen.findByText(/analyzed sessions/);
}

/** Report tables are collapsed drawers; open the one under test by its title. */
async function openSection(title: string | RegExp) {
  const toggle = await screen.findByRole('button', {
    name: typeof title === 'string' ? new RegExp(`^${title}`) : title,
  });
  await userEvent.click(toggle);
  return toggle;
}

describe('ReportingView — sidebar sections', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockFetch.mockImplementation((url: string) => route(url));
  });

  it('renders the Overview section with totals', async () => {
    await renderView();
    expect(screen.getByText(/2 students across/)).toBeInTheDocument();
  });

  it('leads Overview with counters that open their own section', async () => {
    await renderView();
    await userEvent.click(
      await screen.findByRole('button', { name: /Students needing attention/ }),
    );
    expect(await screen.findByText('Needs Attention')).toBeInTheDocument();
  });

  // The overview table was `mastery_distribution` rendered a second time, minus
  // the evidence column — the same array Objective reports already owns.
  it('does not repeat the objective mastery distribution on the Overview', async () => {
    await renderView();
    expect(screen.queryByText('Objective Mastery Summary')).toBeNull();
    expect(screen.queryByText('Tuple mutability')).toBeNull();
  });

  describe('count-cell drill-down', () => {
    async function openDistribution() {
      await renderView();
      await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
      await openSection('Objective Mastery Distribution');
    }

    it('opens the students behind a count from the number itself', async () => {
      await openDistribution();
      await userEvent.click(
        await screen.findByRole('button', { name: /2 students — Students — Tuple mutability/ }),
      );
      const dialog = screen.getByRole('dialog');
      expect(within(dialog).getByText('Alice')).toBeInTheDocument();
      expect(within(dialog).getByText('Bob')).toBeInTheDocument();
    });

    // The bug this replaces: one "Evidence" button per row, wired to whichever
    // student the state query happened to yield first.
    it('no longer offers a single evidence link on an aggregate row', async () => {
      await openDistribution();
      const table = (await screen.findByText('Tuple mutability')).closest('table');
      expect(within(table as HTMLElement).queryByText('Evidence')).toBeNull();
    });

    it('reads one student\'s transcript with the rest of the set to hand', async () => {
      await openDistribution();
      await userEvent.click(
        await screen.findByRole('button', { name: /2 students — Students — Tuple mutability/ }),
      );
      await userEvent.click(screen.getByRole('button', { name: /Alice/ }));

      expect(screen.getByTestId('evidence-modal')).toHaveTextContent('conv-a');
      expect(screen.getByTestId('pager-position')).toHaveTextContent('1 of 2');
      expect(screen.getByTestId('pager-label')).toHaveTextContent('Alice');
    });

    it('steps to the next student in the set', async () => {
      await openDistribution();
      await userEvent.click(
        await screen.findByRole('button', { name: /2 students — Students — Tuple mutability/ }),
      );
      await userEvent.click(screen.getByRole('button', { name: /Alice/ }));
      await userEvent.click(screen.getByRole('button', { name: 'mock-next' }));

      expect(screen.getByTestId('evidence-modal')).toHaveTextContent('conv-b');
      expect(screen.getByTestId('pager-label')).toHaveTextContent('Bob');
    });

    it('opens only the students in the column that was clicked', async () => {
      await openDistribution();
      await userEvent.click(
        await screen.findByRole('button', { name: /1 student — Mastered — Tuple mutability/ }),
      );
      const dialog = screen.getByRole('dialog');
      expect(within(dialog).getByText('Alice')).toBeInTheDocument();
      expect(within(dialog).queryByText('Bob')).toBeNull();
    });
  });

  // Assignments are a skeleton in MIRA and unused; the table read as an
  // assignment breakdown while actually keying off module co-membership.
  it('does not render the assignment gaps table', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    expect(screen.queryByText(/Assignment Gaps/)).toBeNull();
    expect(screen.queryByText('In-silico PCR')).toBeNull();
  });

  // Students holding an open misconception, alongside — not instead of — the
  // progress columns.
  it('names the distribution misconception column after what it counts', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await openSection('Objective Mastery Distribution');
    expect(
      await screen.findByRole('columnheader', { name: /Open misconception/ }),
    ).toBeInTheDocument();
  });

  it('names objectives by label, not slug, in the objective reports', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await openSection('Status by Student');
    await openSection('Objective Mastery Distribution');
    expect(screen.getAllByText('Tuple mutability').length).toBeGreaterThan(1);
    expect(screen.queryByText('tuple-mutability')).toBeNull();
  });

  it('names objectives by label, not slug, in the authoring insights', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    await openSection('Criterion Bottlenecks');
    await openSection('Coverage Gaps');
    expect(screen.getAllByText('Tuple mutability').length).toBeGreaterThan(1);
    expect(screen.queryByText('tuple-mutability')).toBeNull();
  });

  it('shows the mastery grid under Objective mastery', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective mastery' }));
    expect(await screen.findByTestId('mastery-grid')).toBeInTheDocument();
  });

  it('renders the objective-keyed reports', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    expect(await screen.findByText('Status by Student')).toBeInTheDocument();
    expect(screen.getByText('What students believe')).toBeInTheDocument();
    // The per-objective tallies head the beliefs rather than being a table of their own.
    expect(screen.queryByText('Misconception Frequency')).toBeNull();
    expect(screen.queryByText('Hidden Tests')).toBeNull();
  });

  // Completion and mastery were a second exercise-keyed table two sections away
  // from the funnel; they are columns on the per-exercise row now.
  it('no longer keeps a separate completion-vs-mastery table', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await screen.findByText('Status by Student');
    expect(screen.queryByText('Completion vs Mastery')).toBeNull();
  });

  it('shows unparented misconceptions under their own heading (not attributed to an objective)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await screen.findByText('What students believe');
    await openSection('What students believe');

    const heading = screen.getByRole('rowheader', { name: 'Not linked to an objective' }).closest('tr');
    // The bucket's own students / still-open counts, on its heading row.
    const cells = within(heading as HTMLElement).getAllByRole('cell').map((c) => c.textContent);
    expect(cells).toEqual(['2', '1']);
    expect(screen.getByText('thinks print returns a string')).toBeInTheDocument();
  });

  it('renders the authoring insights (A1-A3)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    expect(await screen.findByText('Criterion Bottlenecks')).toBeInTheDocument();
    expect(screen.queryByText('Per-Exercise Criterion Scoring')).toBeNull();
    expect(screen.getByText('Coverage Gaps')).toBeInTheDocument();
    // The share of assessed students showing none, as a percentage.
    await openSection('Criterion Bottlenecks');
    expect(screen.getByText('67%')).toBeInTheDocument();
    // A3 untargeted gap label.
    await openSection('Coverage Gaps');
    expect(screen.getByText('No exercise targets it')).toBeInTheDocument();
  });

  it('loads by-exercise history with mastery rollups (A8)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Exercise history' }));
    const select = await screen.findByLabelText('Exercise');
    await userEvent.selectOptions(select, '30');
    expect(await screen.findByText('All demonstrated')).toBeInTheDocument();
  });

  // The picker listed exercises from the per-exercise criterion scoring, which
  // moved onto the engagement row.
  it('lists the exercises that target criteria from the engagement funnel', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Exercise history' }));
    expect(await screen.findByRole('option', { name: 'Tuple Sorter' })).toBeInTheDocument();
    expect(
      mockFetch.mock.calls.some(([u]) => String(u).startsWith('/manager/analytics/engagement')),
    ).toBe(true);
  });

  it('points at the Exercise History search for the axes this section lacks', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Exercise history' }));
    await userEvent.click(await screen.findByRole('button', { name: /search all sessions/i }));
    expect(mockNavigate).toHaveBeenCalledWith('exercise-history');
  });

  it('shows spend & usage with the manager-activities note', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    expect(await screen.findByText('Usage by User')).toBeInTheDocument();
    expect(screen.getByText(/Manager activities/)).toBeInTheDocument();
    expect(screen.getByText('alice')).toBeInTheDocument();
  });

  it('labels the input column as uncached and reports cache writes beside cache reads', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Usage by User');
    // `input_tokens` excludes cached tokens (the provider layer keeps the three
    // buckets disjoint), so a bare "Input Tokens" header reads as a total that
    // is smaller than the cache-read column beside it.
    expect(screen.getByRole('columnheader', { name: /Input \(uncached\)/ })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Input Tokens' })).not.toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Cache Write/ })).toBeInTheDocument();
    const row = screen.getByText('alice').closest('tr') as HTMLElement;
    // uncached 1,000 + read 200 + write 50 — every billed bucket on the row.
    expect(within(row).getByText('1,000')).toBeInTheDocument();
    expect(within(row).getByText('200')).toBeInTheDocument();
    expect(within(row).getByText('50')).toBeInTheDocument();
  });

  it('breaks the manager-activities note down by cache bucket', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Usage by User');
    expect(screen.getByText(/100 uncached input/)).toBeInTheDocument();
    expect(screen.getByText(/cache read/)).toBeInTheDocument();
    expect(screen.getByText(/cache write/)).toBeInTheDocument();
  });

  it('does not fetch authoring insights until that section is opened', async () => {
    await renderView();
    expect(
      mockFetch.mock.calls.some(([u]) => String(u).startsWith('/manager/analytics/authoring-insights')),
    ).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    await screen.findByText('Criterion Bottlenecks');
    expect(
      mockFetch.mock.calls.some(([u]) => String(u).startsWith('/manager/analytics/authoring-insights')),
    ).toBe(true);
  });

  it('opens the evidence modal from a by-exercise transcript link', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Exercise history' }));
    await userEvent.selectOptions(await screen.findByLabelText('Exercise'), '30');
    await userEvent.click(await screen.findByRole('button', { name: 'View' }));
    const modal = await screen.findByTestId('evidence-modal');
    expect(within(modal).getByText('conv-a')).toBeInTheDocument();
  });

  it('charts per-day active students, sessions engaged and messages', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Usage by User');

    expect(await screen.findByTestId('activity-active_users')).toHaveTextContent('points:2');
    expect(screen.getByTestId('activity-sessions_engaged')).toBeInTheDocument();
    expect(screen.getByTestId('activity-messages')).toBeInTheDocument();
    expect(
      mockFetch.mock.calls.some(([u]) =>
        String(u).startsWith('/manager/stats/activity-trend?days=30'),
      ),
    ).toBe(true);
  });

  it('offers a 60-day window and refetches spend and activity together', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Usage by User');

    const select = screen.getByLabelText('Show last');
    expect(within(select).getByRole('option', { name: '60 days' })).toBeInTheDocument();

    mockFetch.mockClear();
    await userEvent.selectOptions(select, '60');

    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(([u]) =>
          String(u).startsWith('/manager/stats/activity-trend?days=60'),
        ),
      ).toBe(true);
    });
    expect(
      mockFetch.mock.calls.some(([u]) =>
        String(u).startsWith('/manager/stats/spend-trend?days=60'),
      ),
    ).toBe(true);
  });

  it('does not fetch the activity trend until Spend & usage is opened', async () => {
    await renderView();
    expect(
      mockFetch.mock.calls.some(([u]) => String(u).startsWith('/manager/stats/activity-trend')),
    ).toBe(false);
  });

  it('asks for a student trend by the username its row carries', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Usage by User');
    await userEvent.click(screen.getByText('alice'));
    await userEvent.click(await screen.findByRole('button', { name: 'Trend' }));

    // The row's user_id IS the username; sending it to an `int` query param
    // answered 422, which the view rendered as "no spend data".
    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(([u]) =>
          String(u).includes('/manager/stats/spend-trend?days=30&user_id=2'),
        ),
      ).toBe(true);
    });
  });

  it('says a student trend failed rather than calling it an empty window', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.startsWith('/manager/stats/spend-trend') && url.includes('user_id')) {
        return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) } as Response);
      }
      return route(url);
    });
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Usage by User');
    await userEvent.click(screen.getByText('alice'));
    await userEvent.click(await screen.findByRole('button', { name: 'Trend' }));

    expect(await screen.findByText(/could not load/i)).toBeInTheDocument();
  });

  it('does not render a Back button (the app shell owns navigation)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: 'Back' })).not.toBeInTheDocument();
  });
});

describe('ReportingView — reading the reports', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockFetch.mockImplementation((url: string) => route(url));
  });

  async function openObjectiveReports() {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await screen.findByText('Status by Student');
  }

  it('lands on eight closed drawers rather than eight open tables', async () => {
    await openObjectiveReports();
    expect(screen.getByRole('button', { name: /^Status by Student/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    // No row content until something is opened.
    expect(screen.queryByText('Alice')).not.toBeInTheDocument();
  });

  it('tells you how many rows a closed drawer holds', async () => {
    await openObjectiveReports();
    expect(screen.getByRole('button', { name: /Status by Student.*2 rows/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Regressions.*empty/ })).toBeInTheDocument();
  });

  it('narrows every table to one student and says so in the header', async () => {
    await openObjectiveReports();
    await userEvent.selectOptions(screen.getByLabelText('Student'), '3');

    expect(screen.getByRole('button', { name: /Status by Student.*1 of 2/ })).toBeInTheDocument();
    await openSection('Status by Student');
    expect(screen.getByText('Bob')).toBeInTheDocument();
    expect(screen.queryByText('Alice')).not.toBeInTheDocument();
  });

  it('narrows by mastery status', async () => {
    await openObjectiveReports();
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'mastered');

    await openSection('Status by Student');
    expect(screen.getByText('Bob')).toBeInTheDocument();
    expect(screen.queryByText('Alice')).not.toBeInTheDocument();
  });

  // Alice is partway through the objective *and* holds a misconception; the
  // filter finds her under either.
  it('finds a student with an open misconception under that status as well as their progress', async () => {
    await openObjectiveReports();
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'misconception');
    await openSection('Status by Student');
    expect(screen.getByText('Alice')).toBeInTheDocument();
    expect(screen.queryByText('Bob')).not.toBeInTheDocument();
  });

  it('leaves aggregate tables alone when a student filter cannot speak to them', async () => {
    await openObjectiveReports();
    await userEvent.selectOptions(screen.getByLabelText('Student'), '3');
    // Per-objective totals have no student column; emptying them would report a
    // gap in the data that does not exist.
    expect(
      screen.getByRole('button', { name: /Objective Mastery Distribution.*1 row/ }),
    ).toBeInTheDocument();
  });

  it('drops empty tables from the page when asked', async () => {
    await openObjectiveReports();
    expect(screen.getByRole('button', { name: /^Regressions/ })).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText('Hide empty tables'));

    expect(screen.queryByRole('button', { name: /^Regressions/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Status by Student/ })).toBeInTheDocument();
  });

  it('sorts a column both ways, then back to the server order', async () => {
    await openObjectiveReports();
    await openSection('Status by Student');
    const table = screen.getByRole('table');
    const students = () =>
      within(table)
        .getAllByRole('row')
        .slice(1)
        .map((row) => within(row).getAllByRole('cell')[1].textContent);
    expect(students()).toEqual(['Alice', 'Bob']);

    const header = within(table).getByRole('button', { name: /Student/ });
    await userEvent.click(header);
    expect(students()).toEqual(['Alice', 'Bob']);
    expect(within(table).getByRole('columnheader', { name: /Student/ })).toHaveAttribute(
      'aria-sort',
      'ascending',
    );

    await userEvent.click(header);
    expect(students()).toEqual(['Bob', 'Alice']);
    expect(within(table).getByRole('columnheader', { name: /Student/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    );

    await userEvent.click(header);
    expect(within(table).getByRole('columnheader', { name: /Student/ })).toHaveAttribute(
      'aria-sort',
      'none',
    );
  });

  it('colour-codes the status column instead of printing raw enum text', async () => {
    await openObjectiveReports();
    await openSection('Status by Student');
    // Scoped to the table: the status filter's own <option> list uses the same words.
    const table = within(screen.getByRole('table'));
    expect(table.getByText('mastered')).toHaveClass('status-chip--mastered');
    expect(table.getByText('partial')).toHaveClass('status-chip--partial');
    expect(table.getByText('1 open')).toHaveClass('status-chip--misconception');
  });

  it('opens the objective debug payload in a dialog, not below the table', async () => {
    // Inline, the dump landed several screens under a full-height table and the
    // button read as inert. The dialog is the fix, so it is what is asserted.
    await openObjectiveReports();
    await openSection('Status by Student');
    await userEvent.click(screen.getAllByRole('button', { name: 'Debug' })[0]);

    const dialog = await screen.findByRole('dialog', { name: 'Objective Debug' });
    expect(within(dialog).getByTestId('debug-json').textContent).toContain('"current_status"');
    // Named the way the table names the row, not by internal ids.
    expect(within(dialog).getByText('Tuple mutability · Alice')).toBeInTheDocument();
  });

  it('closes the debug dialog again', async () => {
    await openObjectiveReports();
    await openSection('Status by Student');
    await userEvent.click(screen.getAllByRole('button', { name: 'Debug' })[0]);
    await screen.findByRole('dialog', { name: 'Objective Debug' });

    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog', { name: 'Objective Debug' })).not.toBeInTheDocument();
  });

  it('reports a failed debug fetch in the dialog rather than silently doing nothing', async () => {
    // A 500 from this endpoint has a plain-text body, so `resp.json()` throws.
    // Swallowing that is what made a broken migration look like a dead button.
    mockFetch.mockImplementation((url: string) => {
      if (url.startsWith('/manager/analytics/debug/objectives/')) {
        return Promise.resolve({
          ok: false,
          status: 500,
          json: () => Promise.reject(new Error('not json')),
        } as unknown as Response);
      }
      return route(url);
    });

    await openObjectiveReports();
    await openSection('Status by Student');
    await userEvent.click(screen.getAllByRole('button', { name: 'Debug' })[0]);

    const dialog = await screen.findByRole('dialog', { name: 'Objective Debug' });
    expect(within(dialog).getByText(/Failed to load objective debug/)).toBeInTheDocument();
  });

  it('groups the sidebar rather than listing ten sections flat', async () => {
    await renderView();
    for (const group of ['Learning', 'Students', 'Authoring', 'Operations']) {
      expect(screen.getByRole('heading', { name: group })).toBeInTheDocument();
    }
  });

  it('moves batch turnaround and parked failures out of Spend & usage', async () => {
    // They only ever sat there because batching is a cost feature; both are
    // operational questions, and Spend is left doing one job.
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Spend & usage' }));
    await screen.findByText('Spend Breakdown — Semester to Date');
    expect(screen.queryByText('Deferred (Batch) Work')).not.toBeInTheDocument();
  });

  it('shows system health on its own section', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'System health' }));
    expect(await screen.findByRole('button', { name: /Responsiveness/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Reply delays/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Pipeline health/ })).toBeInTheDocument();
  });

  it('opens the assisted mastery and engagement sections', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Assisted mastery' }));
    expect(
      await screen.findByRole('button', { name: /Assisted share by objective/ }),
    ).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Engagement' }));
    expect(await screen.findByRole('button', { name: /Per exercise/ })).toBeInTheDocument();
  });

  it('opens the needs-attention triage section', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Needs attention' }));
    expect(await screen.findByText('Needs Attention')).toBeInTheDocument();
    expect(await screen.findByText('Bob')).toBeInTheDocument();
  });

  it('hides the student and status filters where no row carries them', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    await screen.findByText('Criterion Bottlenecks');
    // Authoring insights are cohort aggregates — offering a student filter here
    // would be a control that cannot change what is on screen.
    expect(screen.queryByLabelText('Student')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Hide empty tables')).toBeInTheDocument();
  });

  it('applies the module filter to the objective mastery grid', async () => {
    // The grid is grouped by module on the server and fetched unscoped, so the
    // page-level module selection has to reach the component itself.
    mockFetch.mockImplementation((url: string) => {
      if (url === '/courses') return json([{ slug: 'bio', published: true, starts_at: null, timezone: 'UTC' }]);
      if (url.includes('/modules')) return json([{ id: 4, title: 'Text tools', starts_at: null, ends_at: null }]);
      return route(url);
    });
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective mastery' }));
    // The page opens on the course's active module, as the other sections do.
    expect(await screen.findByTestId('mastery-grid')).toHaveTextContent('module:4');

    await userEvent.selectOptions(screen.getByLabelText('Module'), 'all');
    expect(screen.getByTestId('mastery-grid')).toHaveTextContent('module:all');
  });

  it('filters the exercise history by student', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Exercise history' }));
    await userEvent.selectOptions(await screen.findByLabelText('Exercise'), '30');
    expect(await screen.findByText('All demonstrated')).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Student'), '3');
    expect(screen.queryByText('All demonstrated')).not.toBeInTheDocument();
    expect(screen.getByText(/0 of 1 sessions/)).toBeInTheDocument();
  });
});
