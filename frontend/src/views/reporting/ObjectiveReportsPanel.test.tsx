import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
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
const CAROL = {
  user_id: 'carol',
  username: 'carol',
  preferred_name: 'Carol',
  detail: 'mastered 2026-08-02 → regressed 2026-08-11',
  evidence_link: 'mira://evidence?conv_id=conv-c&user_id=3&tab=transcript',
};

const DATA: ObjectiveAnalytics = {
  status_by_student: [],
  mastery_distribution: [],
  misconception_frequency: [],
  unparented_misconceptions: null,
  hidden_test_results: [],
  regressions: [
    {
      objective_id: 21,
      objective_slug: 'tuple-mutability',
      objective_label: 'Tuple mutability',
      regressed_count: 2,
      rosters: { regressed: [BOB, CAROL] },
    },
    {
      objective_id: 22,
      objective_slug: 'loops',
      objective_label: 'Loops',
      regressed_count: 1,
      rosters: { regressed: [BOB] },
    },
  ],
  students_needing_follow_up: [],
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

  it('opens the students behind a cluster', async () => {
    const onOpenRoster = renderPanel();
    await openRegressions();
    await userEvent.click(
      screen.getByRole('button', { name: /2 students — Regressed — Tuple mutability/ }),
    );
    expect(onOpenRoster).toHaveBeenCalledWith('Regressed — Tuple mutability', [BOB, CAROL]);
  });

  // The two dates are what separate a real regression from the extractor
  // disagreeing with itself a day apart.
  it('carries the dates the objective was held and lost', () => {
    expect(BOB.detail).toMatch(/mastered .* → regressed /);
  });
});
