import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { NeedsAttentionPanel } from './NeedsAttentionPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { NeedsAttention } from './types';

const DATA: NeedsAttention = {
  students: [
    {
      user_id: 'bob',
      username: 'bob',
      preferred_name: 'Bob',
      at_risk_count: 2,
      open_misconception_count: 1,
      regression_count: 1,
      capped_count: 1,
      mastered_count: 0,
      popup_count: 3,
      standalone_count: 0,
      abandoned_count: 2,
      assessed_objective_count: 2,
      never_assessed: false,
      objectives: [
        {
          objective_id: 1,
          objective_slug: 'loops',
          objective_label: 'Loops',
          current_status: 'struggling',
          trend: 'regression',
          pending_unassisted: true,
          evidence_link: 'mira://evidence?conv_id=conv-b&user_id=2&tab=transcript',
        },
        {
          objective_id: 2,
          objective_slug: 'tuple-mutability',
          objective_label: 'Tuple mutability',
          current_status: 'misconception',
          trend: 'stable',
          pending_unassisted: false,
          evidence_link: null,
        },
      ],
    },
    {
      user_id: 'carol',
      username: 'carol',
      preferred_name: 'Carol',
      at_risk_count: 0,
      open_misconception_count: 0,
      regression_count: 0,
      capped_count: 0,
      mastered_count: 0,
      popup_count: 0,
      standalone_count: 0,
      abandoned_count: 0,
      assessed_objective_count: 0,
      never_assessed: true,
      objectives: [],
    },
  ],
};

function renderPanel(data: NeedsAttention = DATA) {
  render(<NeedsAttentionPanel needsAttention={data} filters={NO_REPORT_FILTERS} />);
}

describe('NeedsAttentionPanel', () => {
  it('shows every signal for a student on one row', () => {
    renderPanel();
    const row = screen.getByText('Bob').closest('tr') as HTMLElement;
    expect(within(row).getByTitle('Objectives at risk')).toHaveTextContent('2');
    expect(within(row).getByTitle('Open misconceptions')).toHaveTextContent('1');
    expect(within(row).getByTitle('Unfinished sessions')).toHaveTextContent('2');
  });

  // Every other table drops a student with no rows to render, which makes
  // "never engaged" the failure mode reporting cannot show.
  it('flags a student who has never been assessed', () => {
    renderPanel();
    expect(screen.getByText('Never assessed')).toBeInTheDocument();
  });

  it('opens the objectives behind a student on demand', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Bob/ }));
    expect(screen.getByText('Loops')).toBeInTheDocument();
    expect(screen.getByText('Tuple mutability')).toBeInTheDocument();
  });

  // Opened by the page-level click delegate, like every other evidence anchor
  // in Reporting; the panel's job is to carry the right href.
  it('links each at-risk objective to that student\'s own transcript', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Bob/ }));
    expect(screen.getByRole('link', { name: 'Evidence' })).toHaveAttribute(
      'href',
      'mira://evidence?conv_id=conv-b&user_id=2&tab=transcript',
    );
  });

  it('shows an at-risk objective with no session, without a dead link', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Bob/ }));
    expect(screen.getAllByRole('link', { name: 'Evidence' })).toHaveLength(1);
  });

  it('narrows to the student the page filter names', () => {
    render(
      <NeedsAttentionPanel
        needsAttention={DATA}
        filters={{ student: { userId: 'bob', username: 'bob' }, status: 'all' }}
      />,
    );
    expect(screen.getByText('Bob')).toBeInTheDocument();
    expect(screen.queryByText('Carol')).toBeNull();
  });

  it('says so when nobody needs attention', () => {
    renderPanel({ students: [] });
    expect(screen.getByText(/Nobody is flagged/)).toBeInTheDocument();
  });
});
