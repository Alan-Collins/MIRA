import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { NeedsAttentionPanel } from './NeedsAttentionPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { NeedsAttention, NeedsAttentionRow } from './types';

const BOB: NeedsAttentionRow = {
  user_id: 'bob',
  username: 'bob',
  preferred_name: 'Bob',
  struggling_count: 1,
  open_misconception_count: 1,
  regression_count: 1,
  capped_count: 1,
  not_finished_count: 2,
  popup_count: 3,
  standalone_count: 0,
  last_active: '2026-08-18T10:00:00+00:00',
  inactive: false,
  progress: { mastered: 3, total: 8 },
  never_assessed: false,
  flagged: true,
  objectives: [
    {
      objective_id: 1,
      objective_slug: 'loops',
      objective_label: 'Loops',
      progress: { status: 'struggling', mastered: 0, total: 2 },
      open_misconception_count: 0,
      trend: 'declining',
      pending_unassisted: true,
      evidence_link: 'mira://evidence?conv_id=conv-b&user_id=2&tab=transcript',
    },
    {
      objective_id: 2,
      objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability',
      progress: { status: 'mastered', mastered: 1, total: 1 },
      open_misconception_count: 1,
      trend: 'regression',
      pending_unassisted: false,
      evidence_link: null,
    },
  ],
};

const CAROL: NeedsAttentionRow = {
  ...BOB,
  user_id: 'carol',
  username: 'carol',
  preferred_name: 'Carol',
  struggling_count: 0,
  open_misconception_count: 0,
  regression_count: 0,
  capped_count: 0,
  not_finished_count: 0,
  popup_count: 0,
  last_active: '2026-08-01T10:00:00+00:00',
  inactive: true,
  progress: { mastered: 0, total: 8 },
  never_assessed: true,
  flagged: true,
  objectives: [],
};

const ALICE: NeedsAttentionRow = {
  ...CAROL,
  user_id: 'alice',
  username: 'alice',
  preferred_name: 'Alice',
  last_active: '2026-08-18T10:00:00+00:00',
  inactive: false,
  progress: { mastered: 5, total: 8 },
  never_assessed: false,
  flagged: false,
};

const DATA: NeedsAttention = { students: [BOB, CAROL, ALICE] };

function renderPanel(data: NeedsAttention = DATA) {
  render(<NeedsAttentionPanel needsAttention={data} filters={NO_REPORT_FILTERS} />);
}

const rowFor = (name: string) =>
  (screen.queryByRole('button', { name: new RegExp(name) }) ?? screen.getByText(name)).closest('tr') as HTMLElement;

describe('NeedsAttentionPanel', () => {
  it('shows every signal for a student on one row', () => {
    renderPanel();
    const row = rowFor('Bob');
    expect(within(row).getByTitle('Objectives where the student is struggling')).toHaveTextContent('1');
    expect(within(row).getByTitle('Open misconceptions')).toHaveTextContent('1');
    expect(within(row).getByTitle('Objectives that regressed')).toHaveTextContent('1');
    expect(within(row).getByTitle('Exercises started and not finished')).toHaveTextContent('2');
    expect(within(row).getByTitle('Criteria mastered')).toHaveTextContent('3 of 8');
  });

  // "At risk" counted partial objectives, which mid-course is everyone.
  it('no longer reports an at-risk count', () => {
    renderPanel();
    expect(screen.queryByRole('columnheader', { name: /At risk/ })).toBeNull();
    expect(screen.getByRole('columnheader', { name: /Struggling/ })).toBeInTheDocument();
  });

  it('shows when each student was last active, and flags a quiet one', () => {
    renderPanel();
    expect(screen.getByRole('columnheader', { name: /Last active/ })).toBeInTheDocument();
    expect(within(rowFor('Carol')).getByText('Inactive')).toBeInTheDocument();
    expect(within(rowFor('Bob')).queryByText('Inactive')).toBeNull();
  });

  it('flags a student who opened sessions but was never assessed', () => {
    renderPanel();
    expect(within(rowFor('Carol')).getByText('Never assessed')).toBeInTheDocument();
  });

  // Nothing is wrong for alice; she is listed, but not as a flag.
  it('marks which students are flagged', () => {
    renderPanel();
    expect(rowFor('Bob')).toHaveClass('needs-attention-row--flagged');
    expect(rowFor('Alice')).not.toHaveClass('needs-attention-row--flagged');
  });

  it('opens the objectives behind a student, with progress beside any misconception', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Bob/ }));
    const tuples = screen.getByText('Tuple mutability').closest('li') as HTMLElement;
    expect(within(tuples).getByText('1 of 1')).toBeInTheDocument();
    expect(within(tuples).getByText('1 open misconception')).toBeInTheDocument();
    expect(within(tuples).getByText('regression')).toBeInTheDocument();
  });

  // Opened by the page-level click delegate, like every other evidence anchor
  // in Reporting; the panel's job is to carry the right href.
  it('links each flagged objective to that student\'s own transcript, without dead links', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Bob/ }));
    const links = screen.getAllByRole('link', { name: 'Evidence' });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute('href', 'mira://evidence?conv_id=conv-b&user_id=2&tab=transcript');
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

  it('says so when nobody uses MIRA yet', () => {
    renderPanel({ students: [] });
    expect(screen.getByText(/No students have used MIRA/)).toBeInTheDocument();
  });
});
