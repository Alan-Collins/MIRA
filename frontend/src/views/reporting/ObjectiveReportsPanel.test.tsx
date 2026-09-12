import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ObjectiveReportsPanel } from './ObjectiveReportsPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { ObjectiveAnalytics } from './types';

const BOB = {
  user_id: 'bob',
  username: 'bob',
  preferred_name: 'Bob',
  detail: 'mastered 2026-08-01 → regressed 2026-08-10',
  evidence_link: 'mira://evidence?conv_id=conv-b&user_id=2&tab=transcript',
};
/** The session bob earned it in, paired ahead of the one he lost it in. */
const BOB_EARNED = {
  user_id: 'bob',
  username: 'bob',
  preferred_name: 'Bob',
  detail: 'Earned it — 2026-08-01',
  evidence_link: 'mira://evidence?conv_id=conv-b-earned&user_id=2&tab=transcript',
};
const CAROL = {
  user_id: 'carol',
  username: 'carol',
  preferred_name: 'Carol',
  detail: 'mastered 2026-08-02 → regressed 2026-08-11',
  evidence_link: 'mira://evidence?conv_id=conv-c&user_id=3&tab=transcript',
};

const ALICE_STATUS = {
  objective_id: 21,
  objective_slug: 'tuple-mutability',
  objective_label: 'Tuple mutability',
  user_id: 'alice',
  username: 'alice',
  preferred_name: 'Alice',
  current_status: 'misconception',
  progress: { status: 'mastered', mastered: 2, total: 2 },
  open_misconception_count: 1,
  statuses: ['mastered', 'misconception'],
  regressed: false,
  trend: 'stable',
  evidence_link: 'mira://evidence?conv_id=conv-a&user_id=1&tab=transcript',
};

const DATA: ObjectiveAnalytics = {
  status_by_student: [ALICE_STATUS],
  mastery_distribution: [
    {
      objective_id: 21,
      objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability',
      student_count: 4,
      mastered_count: 1,
      partial_count: 1,
      struggling_count: 1,
      not_observed_count: 1,
      misconception_count: 1,
      rosters: { students: [], mastered: [], partial: [], struggling: [], not_observed: [], misconception: [] },
    },
  ],
  misconception_frequency: [
    {
      objective_id: 21,
      objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability',
      event_count: 3,
      open_count: 2,
      resolved_count: 1,
      student_count: 2,
      rosters: { students: [BOB, CAROL], open: [BOB, CAROL] },
    },
  ],
  misconception_statements: [
    {
      objective_id: 21,
      objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability',
      interpretation: 'thinks a tuple can be modified in place',
      occurrence_count: 3,
      open_count: 2,
      student_count: 2,
      first_seen: '2026-08-01T00:00:00Z',
      last_seen: '2026-08-10T00:00:00Z',
      rosters: { students: [BOB, CAROL] },
    },
    {
      objective_id: null,
      objective_slug: null,
      objective_label: null,
      interpretation: 'thinks print returns a string',
      occurrence_count: 1,
      open_count: 0,
      student_count: 1,
      first_seen: '2026-08-02T00:00:00Z',
      last_seen: '2026-08-02T00:00:00Z',
      rosters: { students: [BOB] },
    },
  ],
  unparented_misconceptions: {
    event_count: 1,
    open_count: 0,
    resolved_count: 1,
    student_count: 1,
    rosters: { students: [BOB] },
  },
  regressions: [
    {
      objective_id: 21,
      objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability',
      regressed_count: 2,
      rosters: { sessions: [BOB, BOB_EARNED, CAROL] },
    },
    {
      objective_id: 22,
      objective_slug: 'loops',
      objective_label: 'Loops',
      regressed_count: 1,
      rosters: { sessions: [BOB] },
    },
  ],
};

function renderPanel(onOpenRoster = vi.fn()) {
  render(
    <ObjectiveReportsPanel
      objectives={DATA}
      filters={NO_REPORT_FILTERS}
      hideEmpty={false}
      objectiveDebug={null}
      objectiveDebugKey={null}
      objectiveDebugLoading={false}
      objectiveDebugError={null}
      onDebug={vi.fn()}
      onCloseDebug={vi.fn()}
      onOpenRoster={onOpenRoster}
    />,
  );
  return onOpenRoster;
}

async function openRegressions() {
  await userEvent.click(screen.getByRole('button', { name: /^Regressions/ }));
}

describe('ObjectiveReportsPanel — status and distribution', () => {
  // The production case: every criterion mastered, and a misconception. The
  // stored status said only "misconception"; the row says both.
  it('shows criterion progress and an open misconception side by side', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Status by Student/ }));
    const row = screen.getByText('Alice').closest('tr') as HTMLElement;
    expect(within(row).getByText('mastered')).toBeInTheDocument();
    expect(within(row).getByText('2 of 2')).toBeInTheDocument();
    expect(within(row).getByText('1 open')).toBeInTheDocument();
  });

  it('gives the distribution columns that add up, and misconceptions beside them', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Objective Mastery Distribution/ }));
    for (const name of [/^Students/, /^Mastered/, /^Partial/, /^Struggling/, /^Not observed/, /Open misconception/]) {
      expect(screen.getByRole('columnheader', { name })).toBeInTheDocument();
    }
    const row = screen.getAllByText('Tuple mutability')[0].closest('tr') as HTMLElement;
    const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent);
    expect(cells.slice(1)).toEqual(['4', '1', '1', '1', '1', '1']);
  });

  // Misconception Frequency was a second table of the same facts as the beliefs.
  it('folds the misconception tallies into the beliefs, and drops hidden tests', () => {
    renderPanel();
    expect(screen.queryByRole('button', { name: /Misconception Frequency/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /Hidden Tests/ })).toBeNull();
  });
});

describe('ObjectiveReportsPanel — what students believe', () => {
  async function openBeliefs() {
    await userEvent.click(screen.getByRole('button', { name: /What students believe/ }));
  }

  // Reporting counted misconceptions and never showed one. A tally of nine
  // cannot change a lecture; the sentence can.
  it('shows the misconception as the extractor worded it', async () => {
    renderPanel();
    await openBeliefs();
    expect(screen.getByText('thinks a tuple can be modified in place')).toBeInTheDocument();
  });

  it('opens the students who hold a belief', async () => {
    const onOpenRoster = renderPanel();
    await openBeliefs();
    await userEvent.click(
      screen.getByRole('button', {
        name: /2 students — Students who believe: thinks a tuple can be modified in place/,
      }),
    );
    expect(onOpenRoster).toHaveBeenCalledWith(
      'Students who believe: thinks a tuple can be modified in place',
      [BOB, CAROL],
      'student',
    );
  });

  // A belief the class got wrong and then fixed is a different fact from one
  // they still hold, and both are worth seeing before next year's lecture.
  it('keeps a resolved belief, with nothing open against it', async () => {
    renderPanel();
    await openBeliefs();
    const row = screen.getByText('thinks print returns a string').closest('tr') as HTMLElement;
    expect(row).toHaveTextContent('0');
  });

  it('says so when a belief hangs off no objective', async () => {
    renderPanel();
    await openBeliefs();
    expect(screen.getByText('Not linked to an objective')).toBeInTheDocument();
  });

  // The per-objective tally that used to be its own table heads its beliefs.
  it('heads each objective\'s beliefs with its student and open counts', async () => {
    const onOpenRoster = renderPanel();
    await openBeliefs();
    const subtotal = screen.getByRole('rowheader', { name: 'Tuple mutability' }).closest('tr') as HTMLElement;
    expect(subtotal).toHaveTextContent('2');
    await userEvent.click(within(subtotal).getByRole('button', { name: /2 students — Open misconceptions — Tuple mutability/ }));
    expect(onOpenRoster).toHaveBeenCalledWith('Open misconceptions — Tuple mutability', [BOB, CAROL], 'student');
  });
});

describe('ObjectiveReportsPanel — regressions', () => {
  // One student losing a concept is between them and the mentor. A cluster on
  // one objective is what a manager can act on.
  it('ranks objectives by how many students regressed', async () => {
    renderPanel();
    await openRegressions();
    const rows = screen.getAllByRole('row').slice(1);
    expect(rows[0]).toHaveTextContent('Tuple mutability');
    expect(rows[0]).toHaveTextContent('2');
  });

  it('no longer lists one row per student', async () => {
    renderPanel();
    await openRegressions();
    expect(screen.queryByRole('columnheader', { name: /Student$/ })).toBeNull();
    expect(screen.getByRole('columnheader', { name: /Students who regressed/ })).toBeInTheDocument();
  });

  // The count is students; the roster it opens is their sessions, paired
  // earned-then-lost so paging right runs the comparison.
  it('opens each student\'s pair of sessions behind a cluster', async () => {
    const onOpenRoster = renderPanel();
    await openRegressions();
    await userEvent.click(
      screen.getByRole('button', { name: /2 students — Regressed — Tuple mutability/ }),
    );
    expect(onOpenRoster).toHaveBeenCalledWith(
      'Regressed — Tuple mutability',
      [BOB, BOB_EARNED, CAROL],
      'session',
    );
  });

  // The two dates are what separate a real regression from the extractor
  // disagreeing with itself a day apart.
  it('carries the dates the objective was held and lost', () => {
    expect(BOB_EARNED.detail).toMatch(/^Earned it/);
    expect(BOB.detail).toMatch(/mastered .* → regressed /);
  });
});
