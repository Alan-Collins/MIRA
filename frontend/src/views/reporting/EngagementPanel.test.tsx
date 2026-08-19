import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EngagementPanel } from './EngagementPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { Engagement } from './types';

const DATA: Engagement = {
  at: '2026-08-18T12:00:00Z',
  funnel: [
    {
      exercise_id: 30, exercise_title: 'Live Drill', exercise_slug: 'live', kind: 'pair_coding',
      module_id: 1, visible: true, visibility_reason: 'visible',
      eligible_count: 3, started_count: 2, in_progress_count: 1, marked_done_count: 1,
      never_started_count: 1, never_ran_count: 1, session_count: 3,
      median_minutes: 12.5, median_turns: 8,
      objectives: [], completed_count: 2, mastered_student_count: 1,
      completed_without_mastery_count: 1, popup_session_count: 4, popup_user_count: 2,
      rosters: {
        completed: [
          { user_id: 'ana', username: 'ana', preferred_name: 'Ana', detail: 'mastered', evidence_link: 'mira://evidence?conv_id=c1&user_id=1&tab=transcript' },
          { user_id: 'bo', username: 'bo', preferred_name: 'Bo', detail: 'completed without mastery', evidence_link: 'mira://evidence?conv_id=c2&user_id=2&tab=transcript' },
        ],
        mastered: [
          { user_id: 'ana', username: 'ana', preferred_name: 'Ana', detail: 'mastered', evidence_link: 'mira://evidence?conv_id=c1&user_id=1&tab=transcript' },
        ],
        without_mastery: [
          { user_id: 'bo', username: 'bo', preferred_name: 'Bo', detail: 'completed without mastery', evidence_link: 'mira://evidence?conv_id=c2&user_id=2&tab=transcript' },
        ],
      },
    },
    {
      exercise_id: 31, exercise_title: 'Closed Drill', exercise_slug: 'closed', kind: 'pair_coding',
      module_id: 1, visible: false, visibility_reason: 'after_available_until',
      eligible_count: 0, started_count: 0, in_progress_count: 0, marked_done_count: 0,
      never_started_count: 0, never_ran_count: 0, session_count: 0,
      median_minutes: null, median_turns: null,
      objectives: [], completed_count: 0, mastered_student_count: 0,
      completed_without_mastery_count: 0, popup_session_count: 0, popup_user_count: 0,
      rosters: { completed: [], mastered: [], without_mastery: [] },
    },
  ],
  repeat_attempts: [
    {
      exercise_id: 30, exercise_title: 'Live Drill', user_id: 'ana', username: 'ana',
      preferred_name: 'Ana', attempt_count: 2, current_status: 'finished', evidence_link: null,
    },
  ],
  abandoned: [
    {
      conv_id: 'pair-bo-1', exercise_id: 30, exercise_title: 'Live Drill', kind: 'pair_coder',
      user_id: 'bo', username: 'bo', preferred_name: 'Bo', turns: 1, ran_code: false,
      created_at: '2026-08-18T09:00:00Z', last_message_at: '2026-08-18T09:01:00Z',
      current_status: 'in_progress', evidence_link: null,
    },
  ],
};

function renderPanel(engagement: Engagement = DATA) {
  render(
    <EngagementPanel
      engagement={engagement}
      filters={NO_REPORT_FILTERS}
      hideEmpty={false}
      onOpenRoster={vi.fn()}
    />,
  );
}

describe('EngagementPanel', () => {

  it('reads one exercise end to end, from eligibility through mastery', async () => {
    renderPanel();
    const row = screen.getByText('Live Drill').closest('tr') as HTMLElement;
    // Eligible → started → marked done → assessed complete → mastered, on one row.
    expect(within(row).getByTitle('Students who can see it')).toHaveTextContent('3');
    expect(within(row).getByTitle('Marked done by the student')).toHaveTextContent('1');
    expect(within(row).getByTitle('Judged complete by the extractor')).toHaveTextContent('2');
  });

  // Two different facts that "finished" and "completed" used to blur: the
  // student's own flag, and the pipeline's verdict on the transcript.
  it('keeps the student\'s own done flag apart from the pipeline\'s verdict', () => {
    renderPanel();
    expect(screen.getByRole('columnheader', { name: /Marked done/ })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: /Assessed complete/ })).toBeInTheDocument();
  });

  it('opens the students behind a completion count', async () => {
    const onOpenRoster = vi.fn();
    render(
      <EngagementPanel
        engagement={DATA}
        filters={NO_REPORT_FILTERS}
        hideEmpty={false}
        onOpenRoster={onOpenRoster}
      />,
    );
    await userEvent.click(
      screen.getByRole('button', { name: /1 student — Completed without mastery — Live Drill/ }),
    );
    expect(onOpenRoster).toHaveBeenCalledWith(
      'Completed without mastery — Live Drill',
      DATA.funnel[0].rosters?.without_mastery,
    );
  });
  it('states when the visibility windows were judged', () => {
    // The eligible figure moves as windows open and close, so a reader has to
    // know when it was true.
    renderPanel(DATA);
    expect(screen.getByText(/Eligible counts the students who can see it/)).toBeInTheDocument();
  });

  it('flags an exercise nobody can currently see', () => {
    renderPanel(DATA);
    expect(screen.getByText('not visible')).toBeInTheDocument();
  });

  it('shows the funnel columns for a live exercise', () => {
    renderPanel(DATA);
    const row = screen.getByText('Live Drill').closest('tr') as HTMLElement;
    const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent);
    // eligible, started, marked done, assessed complete, mastered, no mastery,
    // never started
    expect(cells.slice(1, 8)).toEqual(['3', '2', '1', '2', '1', '1', '1']);
  });

  it('formats a median time on task', () => {
    renderPanel(DATA);
    expect(screen.getByText('13m')).toBeInTheDocument();
  });

  it('lists a student who retried', async () => {
    renderPanel(DATA);
    await userEvent.click(screen.getByRole('button', { name: /Repeat attempts/ }));
    expect(screen.getByText('Ana')).toBeInTheDocument();
  });

  it('says whether an abandoned session ever ran anything', async () => {
    renderPanel(DATA);
    await userEvent.click(screen.getByRole('button', { name: /Unfinished sessions/ }));
    const row = screen.getByText('Bo').closest('tr') as HTMLElement;
    expect(row.textContent).toContain('no');
  });

  it('renders without data rather than crashing', () => {
    render(
      <EngagementPanel
        engagement={undefined}
        filters={NO_REPORT_FILTERS}
        hideEmpty={false}
        onOpenRoster={vi.fn()}
      />,
    );
    expect(screen.getByRole('button', { name: /Per exercise/ })).toBeInTheDocument();
  });
});
