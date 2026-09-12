import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EngagementPanel } from './EngagementPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { Engagement, FunnelRow, RosterEntry } from './types';

const entry = (username: string, detail: string | null = null): RosterEntry => ({
  user_id: username,
  username,
  preferred_name: username[0].toUpperCase() + username.slice(1),
  detail,
  evidence_link: `mira://evidence?conv_id=c-${username}&user_id=1&tab=transcript`,
});

const EMPTY_ROSTERS = {
  not_started: [], completed: [], marked_done: [], restarted: [], not_finished: [],
  demonstrated_all: [], demonstrated_some: [], demonstrated_none: [], misconception: [],
  mentor_help: [], passed_without_demonstration: [],
};

const LIVE: FunnelRow = {
  exercise_id: 30, exercise_title: 'What is a Bash command', exercise_slug: 'bash', kind: 'ta_office_hours',
  module_id: 1, visible: true, visibility_reason: 'visible',
  eligible_count: 63, started_count: 4, not_started_count: 2, in_progress_count: 1,
  marked_done_count: 1, completion_applicable: true, completed_count: 3,
  restarted_count: 1, not_finished_count: 1,
  assessed_count: 3, demonstration_applicable: true,
  demonstrated_all_count: 1, demonstrated_some_count: 1, demonstrated_none_count: 1,
  misconception_count: 1, mentor_help_count: 1,
  tests_passed_count: 1, passed_without_demonstration_count: 1,
  session_count: 5, median_minutes: 12.5, median_turns: 8,
  popup_session_count: 1, popup_user_count: 1,
  criteria: [
    {
      criterion_id: 7, criterion_label: 'short vs long flags',
      counts: { mastered: 1, partial: 1, struggling: 0, not_observed: 1, misconception: 1 },
      rosters: { mastered: [entry('ana')], partial: [entry('bo')], struggling: [], not_observed: [entry('cy')], misconception: [entry('ana', 'thinks long flags must be piped')] },
    },
  ],
  rosters: {
    ...EMPTY_ROSTERS,
    demonstrated_all: [entry('ana', '2 of 2 criteria mastered')],
    demonstrated_some: [entry('bo')],
    demonstrated_none: [entry('cy')],
    misconception: [entry('ana', 'thinks long flags must be piped (still open)')],
    not_finished: [entry('bo', '3 turns, last active 2026-08-10')],
  },
};

const UNTARGETED: FunnelRow = {
  ...LIVE,
  exercise_id: 31, exercise_title: 'Closed Drill', kind: 'pair_coding', visible: false,
  visibility_reason: 'after_available_until', eligible_count: 0, started_count: 0,
  not_started_count: 0, marked_done_count: 0, completion_applicable: false, completed_count: 0,
  restarted_count: 0, not_finished_count: 0, assessed_count: 0, demonstration_applicable: false,
  demonstrated_all_count: 0, demonstrated_some_count: 0, demonstrated_none_count: 0,
  misconception_count: 0, mentor_help_count: 0, tests_passed_count: 0,
  passed_without_demonstration_count: 0, session_count: 0, median_minutes: null, median_turns: null,
  criteria: [], rosters: EMPTY_ROSTERS,
};

const DATA: Engagement = { at: '2026-08-18T12:00:00Z', funnel: [LIVE, UNTARGETED] };

function renderPanel(onOpenRoster = vi.fn(), engagement: Engagement | undefined = DATA) {
  render(
    <EngagementPanel engagement={engagement} filters={NO_REPORT_FILTERS} hideEmpty={false} onOpenRoster={onOpenRoster} />,
  );
  return onOpenRoster;
}

const liveRow = () => screen.getByRole('button', { name: 'What is a Bash command' }).closest('tr') as HTMLElement;

describe('EngagementPanel', () => {
  // The production case: the exercise drew out the idea and surfaced a wrong
  // belief. It must read as both, not as "No mastery".
  it('counts demonstration and misconceptions in separate columns', () => {
    renderPanel();
    expect(screen.queryByRole('columnheader', { name: /No mastery/ })).toBeNull();
    expect(screen.getByRole('columnheader', { name: /All/ })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Misconception surfaced/ })).toBeInTheDocument();
    expect(within(liveRow()).getByRole('button', { name: /1 student — Demonstrated all — What is a Bash command/ })).toBeInTheDocument();
    expect(within(liveRow()).getByRole('button', { name: /1 student — Misconception surfaced — What is a Bash command/ })).toBeInTheDocument();
  });

  it('opens the students behind a learning count', async () => {
    const onOpenRoster = renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /1 student — Demonstrated none — What is a Bash command/ }));
    expect(onOpenRoster).toHaveBeenCalledWith('Demonstrated none — What is a Bash command', LIVE.rosters?.demonstrated_none, 'student');
  });

  it('reads one exercise end to end, in column order', () => {
    renderPanel();
    const cells = Array.from(liveRow().querySelectorAll('td')).map((c) => c.textContent);
    // eligible, started, not started, marked done, assessed complete, restarted,
    // not finished, assessed, all, some, none, misconception, mentor help,
    // tests passed with none shown, median time, median turns
    expect(cells.slice(1)).toEqual(['63', '4', '2', '1', '3', '1', '1', '3', '1', '1', '1', '1', '1', '1', '13m', '8']);
  });

  it('shows a dash where the exercise defines nothing to assess', () => {
    renderPanel();
    const row = screen.getByRole('button', { name: 'Closed Drill' }).closest('tr') as HTMLElement;
    expect(within(row).getByTitle('Assessed complete')).toHaveTextContent('—');
    expect(within(row).getByTitle('Demonstrated all targeted criteria')).toHaveTextContent('—');
  });

  it('keeps the student\'s own done flag apart from the assessed verdict', () => {
    renderPanel();
    expect(screen.getByRole('columnheader', { name: /Marked done/ })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Assessed complete/ })).toBeInTheDocument();
  });

  it('labels the per-session medians as per session', () => {
    renderPanel();
    expect(screen.getByRole('columnheader', { name: /Median time \/ session/ })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Median turns \/ session/ })).toBeInTheDocument();
  });

  it('opens an exercise\'s criterion breakdown from its row', async () => {
    const onOpenRoster = renderPanel();
    expect(screen.queryByText('short vs long flags')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'What is a Bash command' }));
    const breakdown = screen.getByRole('table', { name: /Criteria — What is a Bash command/ });
    expect(within(breakdown).getByText('short vs long flags')).toBeInTheDocument();
    await userEvent.click(within(breakdown).getByRole('button', { name: /1 student — Misconception — short vs long flags/ }));
    expect(onOpenRoster).toHaveBeenCalledWith('Misconception — short vs long flags', LIVE.criteria[0].rosters.misconception, 'student');
  });

  it('explains that not started counts only students who use MIRA', () => {
    renderPanel();
    expect(screen.getByText(/students who use MIRA/)).toBeInTheDocument();
  });

  it('flags an exercise nobody can currently see', () => {
    renderPanel();
    expect(screen.getByText('not visible')).toBeInTheDocument();
  });

  it('renders without data rather than crashing', () => {
    renderPanel(vi.fn(), undefined);
    expect(screen.getByRole('button', { name: /Per exercise/ })).toBeInTheDocument();
  });
});
