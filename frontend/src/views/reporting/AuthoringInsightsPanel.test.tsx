import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AuthoringInsightsPanel } from './AuthoringInsightsPanel';
import type { AuthoringInsights, RosterEntry } from './types';

const CY: RosterEntry = {
  user_id: 'cy', username: 'cy', preferred_name: 'Cy', detail: 'not_observed',
  evidence_link: 'mira://evidence?conv_id=c-cy&user_id=3&tab=transcript',
};

const DATA: AuthoringInsights = {
  criterion_bottlenecks: [
    {
      criterion_id: 2, criterion_label: 'knows int', objective_slug: 'types', objective_label: 'Types',
      exercise_count: 1, student_count: 4, mastered_count: 1, partial_count: 0, none_count: 3,
      misconception_count: 1, none_rate: 0.75,
      rosters: { students: [], mastered: [], partial: [], none: [CY], misconception: [CY] },
    },
  ],
  coverage_gaps: [
    { criterion_id: 3, criterion_label: 'knows float', objective_slug: 'types', objective_label: 'Types', reason: 'never_observed' },
  ],
};

function renderPanel(onOpenRoster = vi.fn()) {
  render(<AuthoringInsightsPanel authoring={DATA} hideEmpty={false} onOpenRoster={onOpenRoster} />);
  return onOpenRoster;
}

describe('AuthoringInsightsPanel', () => {
  // Bottlenecks answer "which criterion do our exercises fail to draw out",
  // so they are ranked and read by the share showing none of it.
  it('shows each criterion\'s per-exercise outcome and the share showing none', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Criterion Bottlenecks/ }));
    for (const name of [/^Exercises/, /^Assessed/, /^Mastered/, /^Partial/, /^None$/, /Misconception/, /None rate/]) {
      expect(screen.getByRole('columnheader', { name })).toBeInTheDocument();
    }
    const row = screen.getByText('knows int').closest('tr') as HTMLElement;
    expect(within(row).getByText('75%')).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: /Stall rate/ })).toBeNull();
  });

  it('opens the students who showed none of a criterion', async () => {
    const onOpenRoster = renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Criterion Bottlenecks/ }));
    await userEvent.click(screen.getByRole('button', { name: /3 students — None — knows int/ }));
    expect(onOpenRoster).toHaveBeenCalledWith('None — knows int', [CY], 'student');
  });

  // The per-exercise scoring is the drill-down on the per-exercise table now.
  it('no longer repeats the per-exercise criterion scoring', () => {
    renderPanel();
    expect(screen.queryByRole('button', { name: /Per-Exercise Criterion Scoring/ })).toBeNull();
  });

  it('keeps coverage gaps', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Coverage Gaps/ }));
    expect(screen.getByText('Never observed')).toBeInTheDocument();
  });
});
