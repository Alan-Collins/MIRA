import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'manager-token' }));

// Keep heavy/charting children out of the ReportingView unit tests.
vi.mock('../components/manager/MasteryGrid', () => ({
  MasteryGrid: () => <div data-testid="mastery-grid" />,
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
  EvidenceModal: ({ convId }: { convId: string }) => <div data-testid="evidence-modal">{convId}</div>,
}));

import { ReportingView } from './ReportingView';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function json(body: unknown) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) } as Response);
}

const OVERVIEW = {
  totals: { session_count: 6, student_count: 2, exercise_count: 2 },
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
        evidence_link: 'mira://evidence?conv_id=conv-a&user_id=2&tab=transcript',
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
        evidence_link: null,
      },
    ],
    misconception_frequency: [
      { objective_id: 21, objective_slug: 'tuple-mutability', objective_label: 'Tuple mutability', event_count: 3, open_count: 2, resolved_count: 1, student_count: 1, evidence_link: null },
    ],
    regression_cases: [
      {
        objective_id: 21,
        objective_slug: 'tuple-mutability',
        objective_label: 'Tuple mutability',
        user_id: '2',
        username: 'alice',
        preferred_name: 'Alice',
        current_status: 'misconception',
        trend: 'regression',
        evidence_link: null,
      },
    ],
    exercise_completion_vs_mastery: [
      { exercise_id: 30, exercise_title: 'Tuple Sorter', completed_count: 2, mastered_student_count: 1, completed_without_mastery_count: 1, popup_session_count: 0, evidence_link: null },
    ],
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

const USERS = [{ id: 2, username: 'alice', role: 'user', created_at: '2024-01-01T00:00:00Z' }];

function route(url: string) {
  if (url === '/courses') return json([]);
  if (url.includes('/modules')) return json([]);
  if (url === '/manager/users') return json(USERS);
  if (url.startsWith('/manager/analytics/overview')) return json(OVERVIEW);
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

describe('ReportingView — sidebar sections', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockFetch.mockImplementation((url: string) => route(url));
  });

  it('renders the Overview section with totals and an objective summary', async () => {
    await renderView();
    expect(screen.getByText(/2 students across/)).toBeInTheDocument();
    expect(screen.getByText('Objective Mastery Summary')).toBeInTheDocument();
  });

  it('names objectives by label, not slug, in the overview summary', async () => {
    await renderView();
    expect(await screen.findByText('Tuple mutability')).toBeInTheDocument();
    expect(screen.queryByText('tuple-mutability')).toBeNull();
  });

  it('names objectives by label, not slug, in the objective reports', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    await screen.findByText('Completion vs Mastery');
    // Mastery distribution, misconception frequency, regressions, status-by-student
    // and assignment gaps all name the same objective.
    expect(screen.getAllByText('Tuple mutability').length).toBeGreaterThan(1);
    expect(screen.queryByText('tuple-mutability')).toBeNull();
  });

  it('names objectives by label, not slug, in the authoring insights', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    await screen.findByText('Criterion Bottlenecks');
    expect(screen.getAllByText('Tuple mutability').length).toBeGreaterThan(1);
    expect(screen.queryByText('tuple-mutability')).toBeNull();
  });

  it('shows the mastery grid under Objective mastery', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective mastery' }));
    expect(await screen.findByTestId('mastery-grid')).toBeInTheDocument();
  });

  it('renders objective reports including completion-vs-mastery', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Objective reports' }));
    expect(await screen.findByText('Completion vs Mastery')).toBeInTheDocument();
    expect(screen.getByText('Status by Student')).toBeInTheDocument();
    expect(screen.getByText('Misconception Frequency')).toBeInTheDocument();
    // Open vs resolved counts are surfaced per objective alongside the total.
    expect(screen.getByText('Open')).toBeInTheDocument();
    expect(screen.getByText('Resolved')).toBeInTheDocument();
  });

  it('renders the authoring insights (A1-A3)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Authoring insights' }));
    expect(await screen.findByText('Criterion Bottlenecks')).toBeInTheDocument();
    expect(screen.getByText('Per-Exercise Criterion Scoring')).toBeInTheDocument();
    expect(screen.getByText('Coverage Gaps')).toBeInTheDocument();
    // A2 stall rate rendered as a percentage.
    expect(screen.getByText('67%')).toBeInTheDocument();
    // A3 untargeted gap label.
    expect(screen.getByText('No exercise targets it')).toBeInTheDocument();
  });

  it('loads by-exercise history with mastery rollups (A8)', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: 'Exercise history' }));
    const select = await screen.findByLabelText('Exercise');
    await userEvent.selectOptions(select, '30');
    expect(await screen.findByText('All mastered')).toBeInTheDocument();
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
