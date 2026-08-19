import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { SpendBreakdownResponse } from './SpendBreakdown';
import { SpendBreakdown } from './SpendBreakdown';

/** A minimal label row; token counts are irrelevant to grouping. */
function spendRow(label: string, spend: number) {
  return {
    label,
    spend_usd: spend,
    input_tokens: 100, output_tokens: 50,
    cache_read_tokens: 0, cache_creation_tokens: 0,
    sub_labels: [],
  };
}

const USAGE = [
  { kind: 'student', session_count: 9, message_count: 120 },
  { kind: 'pair_coder', session_count: 4, message_count: 60 },
];

const FIXTURE: SpendBreakdownResponse = {
  total_spend_usd: 25.0,
  by_model: {
    'claude-sonnet-4-6': 20.0,
    'claude-haiku-4-5-20251001': 5.0,
  },
  categories: [
    {
      category: 'live_conversation',
      spend_usd: 12.0,
      labels: [
        {
          label: 'student',
          spend_usd: 7.0,
          input_tokens: 1000, output_tokens: 500,
          cache_read_tokens: 200, cache_creation_tokens: 50,
          sub_labels: [],
        },
        {
          label: 'pair_coder',
          spend_usd: 5.0,
          input_tokens: 800, output_tokens: 300,
          cache_read_tokens: 100, cache_creation_tokens: 20,
          sub_labels: [],
        },
      ],
    },
    {
      category: 'post_session_pipeline',
      spend_usd: 9.0,
      labels: [
        {
          label: 'learning_evidence_extraction',
          spend_usd: 6.0,
          input_tokens: 2000, output_tokens: 100,
          cache_read_tokens: 0, cache_creation_tokens: 0,
          sub_labels: [
            {
              sub_label: 'student',
              spend_usd: 4.0,
              input_tokens: 1500, output_tokens: 80,
              cache_read_tokens: 0, cache_creation_tokens: 0,
            },
            {
              sub_label: 'pair_coder',
              spend_usd: 2.0,
              input_tokens: 500, output_tokens: 20,
              cache_read_tokens: 0, cache_creation_tokens: 0,
            },
          ],
        },
        {
          label: 'manager_analytics',
          spend_usd: 3.0,
          input_tokens: 1000, output_tokens: 50,
          cache_read_tokens: 0, cache_creation_tokens: 0,
          sub_labels: [],
        },
      ],
    },
    {
      category: 'course_setup',
      spend_usd: 3.0,
      labels: [
        {
          label: 'course_objective_extraction',
          spend_usd: 3.0,
          input_tokens: 1000, output_tokens: 0,
          cache_read_tokens: 0, cache_creation_tokens: 0,
          sub_labels: [],
        },
      ],
    },
    {
      category: 'utility',
      spend_usd: 1.0,
      labels: [
        {
          label: 'auto_title',
          spend_usd: 1.0,
          input_tokens: 200, output_tokens: 10,
          cache_read_tokens: 0, cache_creation_tokens: 0,
          sub_labels: [],
        },
      ],
    },
  ],
};

describe('SpendBreakdown', () => {

  // "Usage by kind" was a two-column table — sessions and messages per kind —
  // sitting under a breakdown that already had a row per kind. Same key, twice
  // on one page.
  it('sums sessions and messages over the kinds a group covers', () => {
    render(<SpendBreakdown breakdown={FIXTURE} usageByKind={USAGE} />);
    const row = screen.getByText('Exercises').closest('tr') as HTMLElement;
    expect(within(row).getByTitle('Sessions')).toHaveTextContent('13');
    expect(within(row).getByTitle('Messages')).toHaveTextContent('180');
  });

  it('shows one kind\'s own sessions on its drill-down row', async () => {
    render(<SpendBreakdown breakdown={FIXTURE} usageByKind={USAGE} />);
    await userEvent.click(screen.getByRole('button', { name: /Expand Exercises breakdown/ }));
    const row = screen.getByText(/from TA office hours sessions/).closest('tr') as HTMLElement;
    expect(within(row).getByTitle('Sessions')).toHaveTextContent('9');
    expect(within(row).getByTitle('Messages')).toHaveTextContent('120');
  });

  it('leaves a label with no sessions of its own blank rather than zero', () => {
    render(<SpendBreakdown breakdown={FIXTURE} usageByKind={USAGE} />);
    // A pipeline label is not a session kind; a 0 there would read as "nobody
    // used it" rather than "this is not that sort of thing".
    const row = screen.getByText('objective extraction').closest('tr') as HTMLElement;
    expect(within(row).getByTitle('Sessions')).toHaveTextContent('—');
  });

  it('renders without usage data at all', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    const row = screen.getByText('Exercises').closest('tr') as HTMLElement;
    expect(within(row).getByTitle('Sessions')).toHaveTextContent('—');
  });
  it('renders the total spend prominently', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    // The total appears in both the header and the model-totals footer; both
    // are valid, so we just confirm at least one renders.
    expect(screen.getAllByText('$25.00').length).toBeGreaterThan(0);
    expect(screen.getByText(/semester total/i)).toBeInTheDocument();
  });

  it('renders each top-level category with its display name', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    expect(screen.getByText('exercises/mentor sessions')).toBeInTheDocument();
    expect(screen.getByText('post-session pipeline')).toBeInTheDocument();
    expect(screen.getByText('course setup')).toBeInTheDocument();
    expect(screen.getByText('utility')).toBeInTheDocument();
    // Raw internal category names are never shown.
    expect(screen.queryByText('live_conversation')).not.toBeInTheDocument();
  });

  it('groups live-conversation personas into Exercises and mentor sessions rows', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    expect(screen.getByText('Exercises')).toBeInTheDocument();
    // Component personas are hidden until the group is expanded; raw labels never show.
    expect(screen.queryByText('student')).not.toBeInTheDocument();
    expect(screen.queryByText('pair_coder')).not.toBeInTheDocument();
  });

  it('folds every exercise kind into the Exercises group, not loose rows', () => {
    // predict-and-run, AI-assisted dev and test-out all post-date the original
    // three-member group. Left out of it they render as their own rows beside
    // it, so the "Exercises" figure understates what exercises actually cost.
    const breakdown = {
      total_spend_usd: 4,
      by_model: { 'claude-sonnet-4-6': 4 },
      categories: [
        {
          category: 'live_conversation',
          spend_usd: 4,
          labels: [
            spendRow('student', 1),
            spendRow('predict_run', 1),
            spendRow('ai_assisted_dev', 1),
            spendRow('testout', 1),
          ],
        },
      ],
    };
    render(<SpendBreakdown breakdown={breakdown} />);

    expect(screen.getByText('Exercises')).toBeInTheDocument();
    for (const raw of ['predict_run', 'ai_assisted_dev', 'testout']) {
      expect(screen.queryByText(raw)).not.toBeInTheDocument();
    }
  });

  it('shows display names for the newer exercise kinds when expanded', async () => {
    const user = userEvent.setup();
    const breakdown = {
      total_spend_usd: 3,
      by_model: { 'claude-sonnet-4-6': 3 },
      categories: [
        {
          category: 'live_conversation',
          spend_usd: 3,
          labels: [
            spendRow('predict_run', 1),
            spendRow('ai_assisted_dev', 1),
            spendRow('testout', 1),
          ],
        },
      ],
    };
    render(<SpendBreakdown breakdown={breakdown} />);
    await user.click(screen.getByRole('button', { name: /expand Exercises breakdown/i }));

    expect(screen.getByText(/predict & run/i)).toBeInTheDocument();
    expect(screen.getByText(/AI-assisted dev/i)).toBeInTheDocument();
    expect(screen.getByText(/test-out quiz/i)).toBeInTheDocument();
  });

  it('uses display names for pipeline labels and never shows raw labels', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    expect(screen.getByText('learning evidence')).toBeInTheDocument();
    expect(screen.getByText('auto-title')).toBeInTheDocument();
    expect(screen.queryByText('learning_evidence_extraction')).not.toBeInTheDocument();
    expect(screen.queryByText('auto_title')).not.toBeInTheDocument();
  });

  it('reveals component personas (with display names) when the Exercises group is expanded', async () => {
    const user = userEvent.setup();
    render(<SpendBreakdown breakdown={FIXTURE} />);
    await user.click(screen.getByRole('button', { name: /expand Exercises breakdown/i }));
    expect(screen.getByText(/from TA office hours sessions/i)).toBeInTheDocument();
    expect(screen.getByText(/from pair coding sessions/i)).toBeInTheDocument();
  });

  it('reveals sub_labels when the parent label row is clicked', async () => {
    const user = userEvent.setup();
    render(<SpendBreakdown breakdown={FIXTURE} />);
    await user.click(screen.getByRole('button', {
      name: /expand learning evidence breakdown/i,
    }));
    expect(screen.getByText(/from TA office hours sessions/i)).toBeInTheDocument();
    expect(screen.getByText(/from pair coding sessions/i)).toBeInTheDocument();
  });

  it('renders an empty state when breakdown is null', () => {
    render(<SpendBreakdown breakdown={null} />);
    expect(screen.getByText(/loading|no spend data/i)).toBeInTheDocument();
  });

  it('renders an empty state when no categories are present', () => {
    render(<SpendBreakdown breakdown={{ total_spend_usd: 0, by_model: {}, categories: [] }} />);
    expect(screen.getByText(/no spend recorded/i)).toBeInTheDocument();
  });

  it('renders a stacked bar SVG when categories are present', () => {
    const { container } = render(<SpendBreakdown breakdown={FIXTURE} />);
    expect(container.querySelector('svg')).toBeInTheDocument();
  });

  it('does not render an expand button for labels without sub_labels', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    // `auto-title` (under utility) has no sub_labels — no expand button
    expect(screen.queryByRole('button', {
      name: /expand auto-title breakdown/i,
    })).not.toBeInTheDocument();
  });

  it('shows model-attributed spend totals', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    // The by_model breakdown should be visible somewhere — claude-sonnet-4-6 share
    const sonnetSpend = screen.getByText(/claude-sonnet/i).closest('*');
    expect(sonnetSpend).not.toBeNull();
    // Also Haiku
    expect(screen.getByText(/claude-haiku/i)).toBeInTheDocument();
  });

  it('sums of label spend match the category spend (sanity)', () => {
    // This is a "shape" guarantee — the component does not recompute these,
    // it just renders whatever the backend sent. The test makes the contract
    // visible.
    const cat = FIXTURE.categories.find((c) => c.category === 'live_conversation')!;
    const labelSum = cat.labels.reduce((s, lb) => s + lb.spend_usd, 0);
    expect(labelSum).toBe(cat.spend_usd);
  });

  it('formats spend values as USD', () => {
    render(<SpendBreakdown breakdown={FIXTURE} />);
    const section = screen.getByText('exercises/mentor sessions').closest('div, section, tr');
    if (!section) throw new Error('exercises/mentor sessions row not found');
    expect(within(section as HTMLElement).getByText('$12.00')).toBeInTheDocument();
  });
});
