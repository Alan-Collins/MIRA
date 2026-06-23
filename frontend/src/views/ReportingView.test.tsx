import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'manager-token' }));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 500,
    json: () => Promise.resolve(body),
  } as Response);
}

const SUMMARY_RESPONSE = {
  by_kind: [
    { kind: 'student', session_count: 3, message_count: 10 },
    { kind: 'pair_coder', session_count: 1, message_count: 4 },
  ],
  // bob listed first to make the spend-sort test meaningful (alice spent more).
  by_user: [
    {
      user_id: '3',
      total_sessions: 1,
      total_messages: 2,
      last_active: '2024-02-15T08:00:00Z',
      input_tokens: 300,
      output_tokens: 150,
      cache_read_tokens: 0,
      cache_creation_tokens: 0,
      effective_input_tokens: 300,
      estimated_spend_usd: 0.50,
      cache_hit_rate: 0,
    },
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
      estimated_spend_usd: 2.50,
      cache_hit_rate: 0.16,
    },
  ],
};

const USERS_RESPONSE = [
  { id: 2, username: 'alice', role: 'user', created_at: '2024-01-01T00:00:00Z' },
  { id: 3, username: 'bob', role: 'user', created_at: '2024-01-02T00:00:00Z' },
];

const OVERVIEW_RESPONSE = {
  totals: {
    session_count: 6,
    student_count: 2,
    exercise_count: 2,
    concern_count: 1,
  },
  most_missed_topics: [
    {
      topic: 'loops',
      session_count: 4,
      user_count: 1,
      evidence_excerpt: 'loop tracing confusion',
      evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=summary',
    },
  ],
  high_repeat_mentor_users: [
    {
      user_id: '2',
      username: 'alice',
      preferred_name: 'Alice',
      mentor_session_count: 3,
      evidence_link: 'mira://evidence?conv_id=mentor-repeat-3&user_id=2&tab=summary',
    },
  ],
  high_abandonment_exercises: [
    {
      exercise_id: 11,
      title: 'Recursion Rescue',
      abandoned_count: 1,
      completed_count: 0,
      insufficient_evidence_count: 1,
      evidence_link: 'mira://evidence?conv_id=student-abandon-1&user_id=3&tab=summary',
    },
  ],
  completed_followed_by_persistent_confusion: [
    {
      user_id: '2',
      username: 'alice',
      preferred_name: 'Alice',
      exercise_id: 10,
      exercise_title: 'Loop Drill',
      topics: ['loops'],
      summary_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=summary',
    },
  ],
  exercise_effectiveness: [
    {
      exercise_id: 11,
      title: 'Recursion Rescue',
      session_count: 2,
      completed_count: 0,
      abandoned_count: 1,
      improved_count: 0,
      mastered_count: 0,
      completion_rate: 0,
      improvement_rate: 0,
      mastery_rate: 0,
      popup_session_count: 1,
      popup_user_count: 1,
      evidence_link: 'mira://evidence?conv_id=student-abandon-1&user_id=3&tab=summary',
    },
  ],
  objectives: {
    status_by_student: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        user_id: '2',
        username: 'alice',
        preferred_name: 'Alice',
        current_status: 'misconception',
        trend: 'regression',
        evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=transcript',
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
        struggling_count: 0,
        partial_count: 0,
        evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=transcript',
      },
    ],
    misconception_frequency: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        event_count: 1,
        student_count: 1,
        evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=transcript',
      },
    ],
    exercise_completion_vs_mastery: [
      {
        exercise_id: 10,
        exercise_title: 'Loop Drill',
        completed_count: 1,
        mastered_student_count: 0,
        completed_without_mastery_count: 1,
        evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=summary',
      },
    ],
    hidden_test_results: [
      {
        exercise_id: 10,
        exercise_title: 'Loop Drill',
        run_count: 1,
        passed_count: 1,
        passed_without_mastery_count: 1,
        runs: [],
      },
    ],
    regression_cases: [],
    assignment_gaps: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        assignment_slug: 'tuple-homework',
        assignment_title: 'Tuple Homework',
        gap_student_count: 1,
      },
    ],
    students_needing_follow_up: [],
  },
};

const CONCERNS_RESPONSE = {
  items: [
    {
      id: 1,
      user_id: '3',
      username: 'bob',
      preferred_name: 'Bobby',
      conv_id: 'student-abandon-1',
      exercise_id: 11,
      exercise_title: 'Recursion Rescue',
      category: 'stress',
      severity: 'high',
      description: 'Repeatedly expressed panic about recursion.',
      evidence_excerpt: 'I still do not get recursion.',
      summary_text: 'Student abandoned after repeated confusion.',
      evidence_link: 'mira://evidence?conv_id=student-abandon-1&user_id=3&tab=transcript',
    },
  ],
};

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

const STUDENT_ANALYTICS_RESPONSE = {
  user_id: '2',
  username: 'alice',
  preferred_name: 'Alice',
  manager_profile_summary: 'Alice needs objective-linked loop practice.',
  manager_profile: null,
  mentor_session_count: 3,
  high_repeat_mentor: true,
  most_missed_topics: [
    {
      topic: 'loops',
      session_count: 4,
      user_count: 1,
      evidence_excerpt: 'loop tracing confusion',
      evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=summary',
    },
  ],
  exercises: [
    {
      exercise_id: 10,
      title: 'Loop Drill',
      latest_status: 'completed',
      latest_effectiveness: 'mixed',
      difficulty_topics: ['loops'],
      persistent_confusion: true,
      evidence_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=summary',
    },
    {
      exercise_id: 11,
      title: 'Recursion Rescue',
      latest_status: 'insufficient_evidence',
      latest_effectiveness: null,
      difficulty_topics: [],
      persistent_confusion: false,
      evidence_link: 'mira://evidence?conv_id=student-insufficient-1&user_id=2&tab=summary',
    },
  ],
  completed_followed_by_persistent_confusion: [
    {
      user_id: '2',
      username: 'alice',
      preferred_name: 'Alice',
      exercise_id: 10,
      exercise_title: 'Loop Drill',
      topics: ['loops'],
      summary_link: 'mira://evidence?conv_id=student-complete-1&user_id=2&tab=summary',
    },
  ],
};

const EXERCISE_DETAIL_RESPONSE = {
  exercise_id: 11,
  title: 'Recursion Rescue',
  description: 'A recursion practice exercise.',
  popup_session_count: 1,
  popup_user_count: 1,
  outcome_counts: {
    completed: 0,
    abandoned: 1,
    insufficient_evidence: 1,
    in_progress: 0,
    not_applicable: 0,
  },
  most_missed_topics: [
    {
      topic: 'recursion',
      session_count: 2,
      user_count: 2,
      evidence_excerpt: 'recursion stack confusion',
      evidence_link: 'mira://evidence?conv_id=student-abandon-1&user_id=3&tab=summary',
    },
  ],
  students: [
    {
      user_id: '3',
      username: 'bob',
      preferred_name: 'Bobby',
      latest_status: 'abandoned',
      latest_effectiveness: 'low',
      difficulty_topics: ['recursion'],
      persistent_confusion: false,
      evidence_link: 'mira://evidence?conv_id=student-abandon-1&user_id=3&tab=summary',
    },
    {
      user_id: '2',
      username: 'alice',
      preferred_name: 'Alice',
      latest_status: 'insufficient_evidence',
      latest_effectiveness: null,
      difficulty_topics: [],
      persistent_confusion: false,
      evidence_link: 'mira://evidence?conv_id=student-insufficient-1&user_id=2&tab=summary',
    },
  ],
};

const EVIDENCE_RESPONSE = {
  conv_id: 'student-abandon-1',
  user_id: '3',
  exercise_id: 11,
  session_kind: 'student',
  transcript_messages: [
    { role: 'user', content: 'I still do not get recursion.', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'Let us trace a smaller example.', ts: '2024-06-15T10:01:00Z' },
  ],
  summary_text: 'Student abandoned after repeated confusion.',
};

const OBJECTIVE_DEBUG_RESPONSE = {
  objective: { objective_id: 21, slug: 'tuple-mutability', label: 'Tuple mutability' },
  state: { current_status: 'misconception', trend: 'regression' },
  evidence_events: [
    {
      event_uid: 'ev-regression',
      evidence_excerpt: 'We can append to the tuple later.',
      status: 'misconception',
      conv_id: 'student-complete-1',
    },
  ],
  hidden_test_runs: [{ run_uid: 'htr-pass', status: 'passed', exit_code: 0 }],
  assignment_gate_explanations: [{ assignment_slug: 'tuple-homework', date_gate: 'after_due' }],
};

const SPEND_TREND_RESPONSE = [
  {
    date: '2026-05-01',
    spend_usd: 0.45,
    effective_input_tokens: 150_000,
    by_top_label: { student: 0.30, learning_evidence_extraction: 0.15 },
  },
  {
    date: '2026-05-02',
    spend_usd: 1.20,
    effective_input_tokens: 400_000,
    by_top_label: { student: 0.90, manager_analytics: 0.30 },
  },
];

const SPEND_BREAKDOWN_RESPONSE = {
  total_spend_usd: 4.5,
  by_model: { 'claude-sonnet-4-6': 4.5 },
  categories: [
    {
      category: 'live_conversation',
      spend_usd: 3.0,
      labels: [
        {
          label: 'student',
          spend_usd: 3.0,
          input_tokens: 1000, output_tokens: 0,
          cache_read_tokens: 0, cache_creation_tokens: 0,
          sub_labels: [],
        },
      ],
    },
    {
      category: 'utility',
      spend_usd: 1.5,
      labels: [
        {
          label: 'auto_title',
          spend_usd: 1.5,
          input_tokens: 500, output_tokens: 0,
          cache_read_tokens: 0, cache_creation_tokens: 0,
          sub_labels: [],
        },
      ],
    },
  ],
};

async function renderView() {
  vi.resetModules();
  const { ReportingView } = await import('./ReportingView');
  return render(<ReportingView />);
}

function installFetchMock() {
  mockFetch.mockImplementation((url: string) => {
    if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
    if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
    if (url === '/exercises/custom-report') return makeResponse([]);
    if (url === '/manager/stats/hourly-active') return makeResponse([]);
    if (url === '/manager/analytics/overview') return makeResponse(OVERVIEW_RESPONSE);
    if (url === '/manager/analytics/concerns') return makeResponse(CONCERNS_RESPONSE);
    if (url === '/manager/stats/spend-breakdown') return makeResponse(SPEND_BREAKDOWN_RESPONSE);
    if (typeof url === 'string' && url.startsWith('/manager/stats/spend-trend')) {
      // Per-user trend includes a user_id filter; both return the same fixture here.
      return makeResponse(SPEND_TREND_RESPONSE);
    }
    if (url === '/manager/stats/user/2') return makeResponse(USER_DETAIL_RESPONSE);
    if (url === '/manager/analytics/students/2') return makeResponse(STUDENT_ANALYTICS_RESPONSE);
    if (url === '/manager/stats/user/2/tokens') return makeResponse([]);
    if (url === '/manager/analytics/exercises/11') return makeResponse(EXERCISE_DETAIL_RESPONSE);
    if (typeof url === 'string' && url.includes('/manager/analytics/debug/objectives/21')) {
      return makeResponse(OBJECTIVE_DEBUG_RESPONSE);
    }
    if (typeof url === 'string' && url.includes('/manager/analytics/evidence/student-abandon-1')) {
      return makeResponse(EVIDENCE_RESPONSE);
    }
    if (typeof url === 'string' && url.includes('/manager/analytics/evidence/student-complete-1')) {
      return makeResponse({
        ...EVIDENCE_RESPONSE,
        conv_id: 'student-complete-1',
        user_id: '2',
        summary_text: 'Completed the loop drill but still needs tracing support.',
      });
    }
    if (typeof url === 'string' && url.includes('/manager/analytics/evidence/mentor-repeat-3')) {
      return makeResponse({
        ...EVIDENCE_RESPONSE,
        conv_id: 'mentor-repeat-3',
        user_id: '2',
      });
    }
    return makeResponse({});
  });
}

describe('ReportingView', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    installFetchMock();
  });

  it('renders manager analytics overview and concerns', async () => {
    await renderView();

    expect(await screen.findByRole('heading', { name: 'Manager Analytics Overview' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Objective Analytics' })).toBeInTheDocument();
    expect(screen.getAllByText('tuple-mutability').length).toBeGreaterThan(0);
    expect(screen.getByText('misconception')).toBeInTheDocument();
    expect(screen.getByText(/6 analyzed sessions\./)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Concern Inbox' })).toBeInTheDocument();
    expect(screen.getByText('Repeatedly expressed panic about recursion.')).toBeInTheDocument();

    // 'student' and 'pair_coder' now appear in both the kind table and the
    // spend-breakdown table, so look for at least one occurrence rather than
    // a unique one.
    expect(screen.getAllByText('student').length).toBeGreaterThan(0);
    expect(screen.getAllByText('pair_coder').length).toBeGreaterThan(0);
    expect(screen.getByText('alice')).toBeInTheDocument();

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/manager/analytics/overview', expect.anything());
      expect(mockFetch).toHaveBeenCalledWith('/manager/analytics/concerns', expect.anything());
    });
  });

  it('opens objective debug drilldown from structured analytics rows', async () => {
    const user = userEvent.setup();
    await renderView();

    const objectiveSection = (await screen.findByRole('heading', { name: 'Objective Analytics' })).closest('section');
    if (!objectiveSection) throw new Error('Objective analytics section not found');

    await user.click(within(objectiveSection).getByRole('button', { name: 'Debug tuple-mutability for Alice' }));

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith('/manager/analytics/debug/objectives/21?user_id=2', expect.anything()),
    );
    expect(await screen.findByText(/ev-regression/)).toBeInTheDocument();
    expect(screen.getByText(/after_due/)).toBeInTheDocument();
  });

  it('loads exercise analytics on demand from the overview section', async () => {
    const user = userEvent.setup();
    await renderView();

    const outcomesHeading = await screen.findByRole('heading', { name: 'Exercise Outcomes & Effectiveness' });
    const outcomesSection = outcomesHeading.closest('section');
    if (!outcomesSection) throw new Error('Exercise outcomes section not found');

    const exerciseRow = within(outcomesSection).getAllByText('Recursion Rescue')[0];
    await user.click(exerciseRow);

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith('/manager/analytics/exercises/11', expect.anything()),
    );
    expect(await screen.findByRole('heading', { name: 'Exercise Detail' })).toBeInTheDocument();
    expect(screen.getByText('A recursion practice exercise.')).toBeInTheDocument();
    expect(screen.getByText(/Completed: 0/)).toBeInTheDocument();
    expect(screen.getByText(/Abandoned: 1/)).toBeInTheDocument();
    expect(screen.getByText('low')).toBeInTheDocument();
  });

  it('shows popup usage column in the exercise table', async () => {
    await renderView();

    const outcomesHeading = await screen.findByRole('heading', { name: 'Exercise Outcomes & Effectiveness' });
    const outcomesSection = outcomesHeading.closest('section');
    if (!outcomesSection) throw new Error('Exercise outcomes section not found');

    expect(within(outcomesSection).getByText('Popup uses')).toBeInTheDocument();
    expect(within(outcomesSection).getAllByText('1').length).toBeGreaterThan(0);
  });

  it('uses the analytics student endpoint in the user drill-down while keeping session navigation', async () => {
    const user = userEvent.setup();
    await renderView();

    await screen.findByRole('heading', { name: 'Usage by User' });
    await user.click(await screen.findByText('alice'));

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/manager/stats/user/2', expect.anything());
      expect(mockFetch).toHaveBeenCalledWith('/manager/analytics/students/2', expect.anything());
    });

    expect(await screen.findByText('Alice has 3 mentor sessions. High repeat mentor usage: Yes.')).toBeInTheDocument();
    expect(screen.getAllByText('Loop Drill').length).toBeGreaterThan(0);

    await user.click(screen.getByRole('button', { name: 'Sessions' }));
    expect(await screen.findByText('student-1')).toBeInTheDocument();

    expect(screen.queryByRole('button', { name: 'Learning Profile' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Analytics' }));
    expect(screen.getByText('Alice needs objective-linked loop practice.')).toBeInTheDocument();
  });

  it('opens, closes, and reopens the same evidence item from reporting links', async () => {
    const user = userEvent.setup();
    await renderView();

    const concernHeading = await screen.findByRole('heading', { name: 'Concern Inbox' });
    const concernSection = concernHeading.closest('section');
    if (!concernSection) throw new Error('Concern section not found');

    const transcriptLink = within(concernSection).getByRole('link', { name: 'Transcript' });
    await user.click(transcriptLink);

    expect(await screen.findByRole('dialog', { name: 'Evidence' })).toBeInTheDocument();
    expect(await screen.findByText('I still do not get recursion.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Close evidence' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Evidence' })).not.toBeInTheDocument());

    await user.click(within(concernSection).getByRole('link', { name: 'Transcript' }));
    expect(await screen.findByRole('dialog', { name: 'Evidence' })).toBeInTheDocument();

    const evidenceCalls = mockFetch.mock.calls.filter(([url]) =>
      typeof url === 'string' && url.includes('/manager/analytics/evidence/student-abandon-1'),
    );
    expect(evidenceCalls).toHaveLength(2);
  });

  it('shows estimated spend in the by-user table', async () => {
    await renderView();
    const heading = await screen.findByRole('heading', { name: 'Usage by User' });
    const section = heading.closest('section');
    if (!section) throw new Error('Usage by User section not found');
    // Alice's spend $2.50 and Bob's $0.50 should both be present, formatted as USD.
    expect(within(section).getByText('$2.50')).toBeInTheDocument();
    expect(within(section).getByText('$0.50')).toBeInTheDocument();
  });

  it('sorts the by-user table by spend descending by default', async () => {
    await renderView();
    const heading = await screen.findByRole('heading', { name: 'Usage by User' });
    const section = heading.closest('section');
    if (!section) throw new Error('Usage by User section not found');
    const usernameCells = within(section).getAllByText(/^(alice|bob)$/);
    // alice spent more, so she should appear first
    expect(usernameCells[0].textContent).toBe('alice');
    expect(usernameCells[1].textContent).toBe('bob');
  });

  it('renders the class spend-trend section with a days selector', async () => {
    await renderView();
    const heading = await screen.findByRole('heading', { name: /Class Spend Trend/i });
    const section = heading.closest('section');
    if (!section) throw new Error('Class Spend Trend section not found');
    // Days selector defaults to "30 days"
    const select = within(section).getByLabelText(/Show last/i) as HTMLSelectElement;
    expect(select.value).toBe('30');
    // SVG line chart renders for the fixture (2 data points)
    expect(section.querySelector('svg')).toBeInTheDocument();
  });

  it('renders the spend breakdown section with categories', async () => {
    await renderView();
    const heading = await screen.findByRole('heading', { name: /Spend Breakdown/i });
    const section = heading.closest('section');
    if (!section) throw new Error('Spend Breakdown section not found');
    expect(within(section).getByText('exercises/mentor sessions')).toBeInTheDocument();
    expect(within(section).getByText('utility')).toBeInTheDocument();
    // Total appears in the header and the footer; both are valid.
    expect(within(section).getAllByText('$4.50').length).toBeGreaterThan(0);
  });

  it('renders a class totals row with aggregated spend', async () => {
    await renderView();
    const heading = await screen.findByRole('heading', { name: 'Usage by User' });
    const section = heading.closest('section');
    if (!section) throw new Error('Usage by User section not found');
    // Total class spend = $2.50 + $0.50 = $3.00
    expect(within(section).getByText(/Total spend/i)).toBeInTheDocument();
    expect(within(section).getByText('$3.00')).toBeInTheDocument();
  });

  it('limits visible rows via Top-N filter', async () => {
    const user = userEvent.setup();
    await renderView();
    const heading = await screen.findByRole('heading', { name: 'Usage by User' });
    const section = heading.closest('section');
    if (!section) throw new Error('Usage by User section not found');

    // Both users visible by default (all)
    expect(within(section).getByText('alice')).toBeInTheDocument();
    expect(within(section).getByText('bob')).toBeInTheDocument();

    // Switch to Top 10 — with only 2 users both remain, confirming no crash/error
    const filter = within(section).getByLabelText(/^Show/i);
    await user.selectOptions(filter, '10');
    expect(within(section).getByText('alice')).toBeInTheDocument();
    expect(within(section).getByText('bob')).toBeInTheDocument();

    // Switch to Top 50 — same 2 users, still visible
    await user.selectOptions(filter, '50');
    expect(within(section).getByText('alice')).toBeInTheDocument();
    expect(within(section).getByText('bob')).toBeInTheDocument();
  });

  it('labels the hourly-active chart with the course timezone, not UTC', async () => {
    // Override the default mock so /courses yields a run with a fixed UTC+5 zone
    // and the hourly endpoint returns some activity (the section is hidden when empty).
    mockFetch.mockImplementation((url: string) => {
      if (url === '/courses') {
        return makeResponse([
          { slug: 's1', published: true, starts_at: '2024-01-01T00:00:00Z', timezone: 'Etc/GMT-5' },
        ]);
      }
      if (url === '/manager/stats/hourly-active') {
        return makeResponse([{ hour: 0, unique_users: 4 }]);
      }
      if (url === '/manager/stats/summary') return makeResponse(SUMMARY_RESPONSE);
      if (url === '/manager/users') return makeResponse(USERS_RESPONSE);
      if (url === '/exercises/custom-report') return makeResponse([]);
      if (url === '/manager/analytics/overview') return makeResponse(OVERVIEW_RESPONSE);
      if (url === '/manager/analytics/concerns') return makeResponse(CONCERNS_RESPONSE);
      if (url === '/manager/stats/spend-breakdown') return makeResponse(SPEND_BREAKDOWN_RESPONSE);
      if (typeof url === 'string' && url.startsWith('/manager/stats/spend-trend')) {
        return makeResponse(SPEND_TREND_RESPONSE);
      }
      if (typeof url === 'string' && url.startsWith('/courses/s1/modules')) return makeResponse([]);
      return makeResponse({});
    });

    await renderView();

    const heading = await screen.findByText(/Active Users by Hour \(GMT\+5\)/);
    expect(heading).toBeInTheDocument();
    expect(screen.queryByText(/Active Users by Hour \(UTC\)/)).not.toBeInTheDocument();
  });
});
