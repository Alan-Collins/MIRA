import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AssistedMasteryPanel } from './AssistedMasteryPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { AssistedMastery } from './types';

const BO = {
  user_id: 'bo',
  username: 'bo',
  preferred_name: 'Bo',
  detail: 'mentor_popup',
  evidence_link: 'mira://evidence?conv_id=conv-bo&user_id=2&tab=transcript',
};
const ANA = {
  user_id: 'ana',
  username: 'ana',
  preferred_name: 'Ana',
  detail: 'unassisted',
  evidence_link: 'mira://evidence?conv_id=conv-ana&user_id=1&tab=transcript',
};

const DATA: AssistedMastery = {
  capped: [],
  by_objective: [
    {
      objective_id: 1,
      objective_slug: 'variable-scope',
      objective_label: 'Variable scope',
      mastery_student_count: 2,
      assisted_student_count: 1,
      popup_count: 1,
      standalone_count: 0,
      assisted_share: 0.5,
      capped_student_count: 1,
      rosters: {
        mastery_students: [ANA, BO],
        assisted_students: [BO],
        capped_students: [BO],
      },
    },
  ],
  by_student: [],
};

const EMPTY: AssistedMastery = { capped: [], by_objective: [], by_student: [] };

function renderPanel(assisted: AssistedMastery, onOpenRoster = vi.fn()) {
  render(
    <AssistedMasteryPanel
      assisted={assisted}
      filters={NO_REPORT_FILTERS}
      hideEmpty={false}
      onOpenRoster={onOpenRoster}
    />,
  );
  return onOpenRoster;
}

async function openSection() {
  await userEvent.click(screen.getByRole('button', { name: /Assisted share by objective/ }));
}

describe('AssistedMasteryPanel', () => {
  it('shows the assisted share as a percentage', async () => {
    renderPanel(DATA);
    await openSection();
    expect(screen.getByText('50%')).toBeInTheDocument();
  });

  it('opens the students behind the assisted count', async () => {
    const onOpenRoster = renderPanel(DATA);
    await openSection();
    await userEvent.click(
      screen.getByRole('button', { name: /1 student — Only with help — Variable scope/ }),
    );
    expect(onOpenRoster).toHaveBeenCalledWith('Only with help — Variable scope', [BO], 'student');
  });

  // An event share moved with how many items the extractor wrote per session.
  it('counts students rather than evidence events', async () => {
    renderPanel(DATA);
    await openSection();
    expect(screen.getByRole('columnheader', { name: /Students who showed mastery/ })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: /Mastery events/ })).toBeNull();
  });

  it('opens the capped students from their own count', async () => {
    const onOpenRoster = renderPanel(DATA);
    await openSection();
    await userEvent.click(
      screen.getByRole('button', { name: /1 student — Capped students — Variable scope/ }),
    );
    expect(onOpenRoster).toHaveBeenCalledWith('Capped students — Variable scope', [BO], 'student');
  });

  // The cap explains to a *student* why they are held at partial. A manager
  // does not clear it person by person, so the per-student tables moved to
  // Needs attention, where they read as triage rather than as a to-do list.
  it('no longer carries the per-student capped and help-seeking tables', async () => {
    renderPanel(DATA);
    expect(screen.queryByText(/Awaiting an unassisted demonstration/)).toBeNull();
    expect(screen.queryByText(/Help-seeking by student/)).toBeNull();
  });

  it('says nothing is recorded rather than showing an empty table', async () => {
    renderPanel(EMPTY);
    await openSection();
    const section = screen.getByRole('button', { name: /Assisted share by objective/ });
    expect(section).toBeInTheDocument();
    expect(screen.getByText('No mastery evidence recorded yet.')).toBeInTheDocument();
  });

  it('counts the rows it is showing in the section bar', async () => {
    renderPanel(DATA);
    const section = screen.getByRole('button', { name: /Assisted share by objective/ });
    expect(within(section).getByText('1 row')).toBeInTheDocument();
  });
});
