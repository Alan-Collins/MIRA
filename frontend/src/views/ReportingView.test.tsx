import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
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
    exercises_completed_without_mastery: 1,
    hidden_tests_passed_without_mastery: 1,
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
        trend: 'regression',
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
    misconception_statements: [],
    unparented_misconceptions: {
      event_count: 2,
      open_count: 1,
      resolved_count: 1,
      student_count: 2,
      evidence_link: null,
    },
    regressions: [],
    hidden_test_results: [
      { exercise_id: 30, exercise_title: 'Tuple Sorter', run_count: 1, passed_count: 1, passed_without_mastery_count: 1 },
    ],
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
    students_needing_follow_up: [],
  },
};

const AUTHORING = {
  per_exercise_criteria: [
    {
      exercise_id: 30,
      exercise_title: 'Tuple Sorter',
      exercise_slug: 'tuple-sorter',
      attempted_count: 3,
      criteria: [
        { criterion_id: 5, criterion_label: 'knows immutability', objective_slug: 'tuple-mutability', counts: { mastered: 1, partial: 1, struggling: 0, misconception: 0, insufficient_evidence: 0, not_observed: 1 } },
      ],
    },
  ],
  criterion_bottlenecks: [
    { criterion_id: 5, criterion_label: 'knows immutability', objective_slug: 'tuple-mutability', objective_label: 'Tuple mutability', student_count: 3, stalled_count: 2, mastered_count: 1, stall_rate: 2 / 3 },
  ],
  coverage_gaps: [
    { criterion_id: 6, criterion_label: 'knows lists', objective_slug: 'tuple-mutability', objective_label: 'Tuple mutability', reason: 'untargeted' },
  ],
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
      mastery_counts: { mastered: 1, partial: 0, struggling: 0, misconception: 0, insufficient_evidence: 0, not_observed: 0 },
      mastery_rollup: 'all_mastered',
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
          at_risk_count: 2,
          open_misconception_count: 1,
          regression_count: 0,
          capped_count: 0,
          mastered_count: 0,
          popup_count: 0,
          standalone_count: 0,
          abandoned_count: 1,
          assessed_objective_count: 2,
          never_assessed: false,
          objectives: [],
        },
      ],
    });
  if (url.startsWith('/manager/analytics/engagement'))
    return json({ at: '2026-08-18T12:00:00Z', funnel: [] });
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

  // "Misconceptions" here counts students currently in that status; the
  // Misconception Frequency table counts events. Same word, two denominators.
  it('names the distribution misconception column after what it counts', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await openSection('Objective Mastery Distribution');
    expect(
      await screen.findByRole('columnheader', { name: /Students with a misconception/ }),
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
    expect(screen.getByText('Misconception Frequency')).toBeInTheDocument();
    // Open vs resolved counts are surfaced per objective alongside the total.
    await openSection('Misconception Frequency');
    expect(screen.getByRole('columnheader', { name: /Open/ })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Resolved/ })).toBeInTheDocument();
  });

  // Completion and mastery were a second exercise-keyed table two sections away
  // from the funnel; they are columns on the per-exercise row now.
  it('no longer keeps a separate completion-vs-mastery table', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await screen.findByText('Status by Student');
    expect(screen.queryByText('Completion vs Mastery')).toBeNull();
  });

  it('shows unparented misconceptions as their own row (not attributed to an objective)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await screen.findByText('Misconception Frequency');
    await openSection('Misconception Frequency');

    const row = screen.getByText('Not linked to an objective').closest('tr');
    expect(row).not.toBeNull();
    // Counts belong to the bucket, not to the objective row above it:
    // events / open / resolved / students.
    const cells = within(row as HTMLElement).getAllByRole('cell').map((c) => c.textContent);
    expect(cells.slice(0, 5)).toEqual(['Not linked to an objective', '2', '1', '1', '2']);
    // The section count includes the bucket: one objective row plus this one.
    expect(screen.getByRole('button', { name: /Misconception Frequency/ })).toHaveTextContent('2');
  });

  it('renders the authoring insights (A1-A3)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    expect(await screen.findByText('Criterion Bottlenecks')).toBeInTheDocument();
    expect(screen.getByText('Per-Exercise Criterion Scoring')).toBeInTheDocument();
    expect(screen.getByText('Coverage Gaps')).toBeInTheDocument();
    // A2 stall rate rendered as a percentage.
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
    expect(await screen.findByText('All mastered')).toBeInTheDocument();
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
    expect(table.getByText('misconception')).toHaveClass('status-chip--misconception');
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
    expect(await screen.findByText('All mastered')).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Student'), '3');
    expect(screen.queryByText('All mastered')).not.toBeInTheDocument();
    expect(screen.getByText(/0 of 1 sessions/)).toBeInTheDocument();
  });
});
