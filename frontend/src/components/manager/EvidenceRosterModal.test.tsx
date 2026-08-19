import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EvidenceRosterModal } from './EvidenceRosterModal';

const ROSTER = [
  { user_id: 'alice', username: 'alice', preferred_name: 'Alice', detail: 'mastered', evidence_link: 'mira://evidence?conv_id=c1&user_id=1&tab=transcript' },
  { user_id: 'bob', username: 'bob', preferred_name: null, detail: 'restated the explanation', evidence_link: 'mira://evidence?conv_id=c2&user_id=2&tab=transcript' },
  { user_id: 'carol', username: 'carol', preferred_name: 'Carol', detail: 'partial', evidence_link: null },
];

describe('EvidenceRosterModal', () => {
  it('lists the students behind the count, by display name', () => {
    render(
      <EvidenceRosterModal
        title="Mastered — Tuple mutability"
        entries={ROSTER}
        onSelect={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText('Mastered — Tuple mutability')).toBeInTheDocument();
    expect(screen.getByText('Alice')).toBeInTheDocument();
    expect(screen.getByText('bob')).toBeInTheDocument();
    expect(screen.getByText('restated the explanation')).toBeInTheDocument();
  });

  it('opens one student\'s evidence at their place in the set', async () => {
    const onSelect = vi.fn();
    render(
      <EvidenceRosterModal title="Mastered" entries={ROSTER} onSelect={onSelect} onClose={vi.fn()} />,
    );
    await userEvent.click(screen.getByRole('button', { name: /bob/ }));
    expect(onSelect).toHaveBeenCalledWith(1);
  });

  // Carol has no session, so two of the three are readable.
  it('reads the whole set from the top', async () => {
    const onSelect = vi.fn();
    render(
      <EvidenceRosterModal title="Mastered" entries={ROSTER} onSelect={onSelect} onClose={vi.fn()} />,
    );
    await userEvent.click(screen.getByRole('button', { name: /Read all 2 transcripts/ }));
    expect(onSelect).toHaveBeenCalledWith(0);
  });

  // A state can predate any session that would evidence it — the row is real,
  // the transcript is not there to open.
  it('shows a student with no session, and does not offer to open one', () => {
    render(
      <EvidenceRosterModal title="Mastered" entries={ROSTER} onSelect={vi.fn()} onClose={vi.fn()} />,
    );
    expect(screen.getByText('Carol')).toBeInTheDocument();
    expect(screen.getByText('No session recorded')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Carol/ })).toBeNull();
  });

  it('counts only the openable transcripts in the read-all action', () => {
    render(
      <EvidenceRosterModal
        title="Mastered"
        entries={[ROSTER[0], ROSTER[2]]}
        onSelect={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByRole('button', { name: /Read all/ })).toBeNull();
  });

  // A regression roster is two sessions per student, and calling them students
  // would make the header disagree with the count that opened it.
  it('names what its entries are', () => {
    render(
      <EvidenceRosterModal
        title="Regressed — Loops"
        entries={ROSTER}
        unit="session"
        onSelect={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText('3 sessions')).toBeInTheDocument();
  });

  it('closes', async () => {
    const onClose = vi.fn();
    render(
      <EvidenceRosterModal title="Mastered" entries={ROSTER} onSelect={vi.fn()} onClose={onClose} />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalled();
  });
});
