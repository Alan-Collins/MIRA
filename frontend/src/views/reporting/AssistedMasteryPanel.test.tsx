import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AssistedMasteryPanel } from './AssistedMasteryPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { AssistedMastery } from './types';

const DATA: AssistedMastery = {
  capped: [
    {
      objective_id: 1,
      objective_slug: 'variable-scope',
      objective_label: 'Variable scope',
      user_id: 'bo',
      username: 'bo',
      preferred_name: 'Bo',
      current_status: 'partial',
      trend: 'improving',
      assistance_context: 'mentor_popup',
      updated_at: '2026-08-18T10:00:00Z',
      evidence_link: 'mira://evidence?conv_id=c1&user_id=8&tab=transcript',
    },
    {
      objective_id: 2,
      objective_slug: 'recursion',
      objective_label: 'Recursion',
      user_id: 'bo',
      username: 'bo',
      preferred_name: 'Bo',
      current_status: 'partial',
      trend: 'improving',
      assistance_context: 'mentor_standalone',
      updated_at: '2026-08-18T11:00:00Z',
      evidence_link: null,
    },
  ],
  by_objective: [
    {
      objective_id: 1,
      objective_slug: 'variable-scope',
      objective_label: 'Variable scope',
      mastery_event_count: 2,
      assisted_event_count: 1,
      popup_count: 1,
      standalone_count: 0,
      assisted_share: 0.5,
      capped_student_count: 1,
      rosters: {
        mastery_events: [
          { user_id: 'ana', username: 'ana', preferred_name: 'Ana', detail: 'unassisted', evidence_link: 'mira://evidence?conv_id=conv-ana&user_id=1&tab=transcript' },
          { user_id: 'bo', username: 'bo', preferred_name: 'Bo', detail: 'mentor_popup', evidence_link: 'mira://evidence?conv_id=conv-bo&user_id=2&tab=transcript' },
        ],
        assisted_events: [
          { user_id: 'bo', username: 'bo', preferred_name: 'Bo', detail: 'mentor_popup', evidence_link: 'mira://evidence?conv_id=conv-bo&user_id=2&tab=transcript' },
        ],
        capped_students: [
          { user_id: 'bo', username: 'bo', preferred_name: 'Bo', detail: 'mentor_popup', evidence_link: 'mira://evidence?conv_id=conv-bo&user_id=2&tab=transcript' },
        ],
      },
    },
  ],
  by_student: [
    {
      user_id: 'ana',
      username: 'ana',
      preferred_name: 'Ana',
      assisted_event_count: 0,
      popup_count: 0,
      standalone_count: 0,
      capped_objective_count: 0,
      mastered_objective_count: 1,
    },
  ],
};

const EMPTY: AssistedMastery = { capped: [], by_objective: [], by_student: [] };

function renderPanel(assisted: AssistedMastery) {
  render(
    <AssistedMasteryPanel
      assisted={assisted}
      filters={NO_REPORT_FILTERS}
      hideEmpty={false}
      onOpenRoster={vi.fn()}
    />,
  );
}

describe('AssistedMasteryPanel', () => {
  it('opens on the capped students, the only actionable table here', () => {
    renderPanel(DATA);
    // Actionable because each row is one person needing one clean run; the
    // other two tables are cohort description. Bo is capped on two objectives.
    expect(screen.getAllByText('Bo')).toHaveLength(2);
  });

  it('names the kind of help rather than the raw enum', async () => {
    renderPanel(DATA);
    // A popup mid-exercise and a separate mentor chat are pedagogically
    // different, and the cap treats them identically — so the table must not.
    expect(screen.getByText('Popup, mid-exercise')).toBeInTheDocument();
    expect(screen.getByText('Mentor chat')).toBeInTheDocument();
  });

  it('shows the assisted share as a percentage', async () => {
    renderPanel(DATA);
    await userEvent.click(screen.getByRole('button', { name: /Assisted share by objective/ }));
    expect(screen.getByText('50%')).toBeInTheDocument();
  });

  it('keeps students with no assisted mastery in the table', async () => {
    renderPanel(DATA);
    await userEvent.click(screen.getByRole('button', { name: /Help-seeking by student/ }));
    // "Needed no help" and "was never assessed" must not look the same.
    expect(screen.getByText('Ana')).toBeInTheDocument();
  });

  it('says nobody is capped rather than showing an empty table', () => {
    renderPanel(EMPTY);
    expect(screen.getByText(/Nobody is currently capped/)).toBeInTheDocument();
  });

  it('narrows to one student when the page filter is set', () => {
    render(
      <AssistedMasteryPanel
        assisted={DATA}
        filters={{ student: { userId: '9', username: 'ana' }, status: 'all' }}
        hideEmpty={false}
        onOpenRoster={vi.fn()}
      />,
    );
    const capped = screen.getByRole('button', { name: /Awaiting an unassisted demonstration/ });
    expect(within(capped).getByText('0 of 2')).toBeInTheDocument();
  });
});
