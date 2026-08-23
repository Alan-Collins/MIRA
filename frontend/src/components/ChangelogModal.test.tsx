import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ChangelogModal, type ChangelogEntry } from './ChangelogModal';

function entry(over: Partial<ChangelogEntry> = {}): ChangelogEntry {
  return {
    id: 1,
    created_at: '2026-08-21T14:00:00Z',
    severity: 'cosmetic',
    sessions_reset: false,
    topic_uid: '',
    student_note: 'Reworded the brief.',
    redacted: false,
    ...over,
  };
}

describe('ChangelogModal', () => {
  it('renders the student note as markdown', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ student_note: '**Bold** fix' })]}
        timeZone="UTC"
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText('Bold').tagName).toBe('STRONG');
  });

  it('heads each entry with its date in the course timezone', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry()]}
        timeZone="Australia/Sydney"
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByRole('heading', { level: 4 })).toHaveTextContent('Aug 22');
  });

  it('keeps the newest entry first', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[
          entry({ id: 2, student_note: 'Newer' }),
          entry({ id: 1, student_note: 'Older' }),
        ]}
        timeZone="UTC"
        onClose={vi.fn()}
      />,
    );
    const notes = screen.getAllByText(/Newer|Older/);
    expect(notes[0]).toHaveTextContent('Newer');
  });

  it('marks entries the student has not read', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ id: 2 }), entry({ id: 1, student_note: 'Old' })]}
        timeZone="UTC"
        unreadIds={[2]}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getAllByText(/· New/)).toHaveLength(1);
  });

  it('says when a change reset sessions', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ sessions_reset: true })]}
        timeZone="UTC"
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText(/Sessions were reset/)).toBeInTheDocument();
  });

  it('names the topic an entry is scoped to', () => {
    render(
      <ChangelogModal
        title="Office Hours"
        entries={[entry({ topic_uid: 'tuples' })]}
        timeZone="UTC"
        topicLabel={(uid) => (uid === 'tuples' ? 'Aisha' : null)}
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByRole('heading', { level: 4 })).toHaveTextContent('Aisha');
  });

  it('shows a withdrawn note as withdrawn rather than dropping the entry', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ redacted: true, student_note: '' })]}
        timeZone="UTC"
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByText(/withdrawn/i)).toBeInTheDocument();
  });

  it('has no tabs and no redact control for a student', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry()]}
        timeZone="UTC"
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByRole('tab')).not.toBeInTheDocument();
    expect(screen.queryByText(/withdraw this note/i)).not.toBeInTheDocument();
  });

  it('offers Public and Internal tabs to a manager', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ internal_note: 'The rubric was too narrow.' })]}
        timeZone="UTC"
        manager
        onClose={vi.fn()}
      />,
    );
    expect(screen.getByRole('tab', { name: 'Public' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Internal' })).toBeInTheDocument();
  });

  it('shows internal notes only on the Internal tab', async () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ internal_note: 'The rubric was too narrow.' })]}
        timeZone="UTC"
        manager
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByText(/rubric was too narrow/)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('tab', { name: 'Internal' }));
    expect(screen.getByText(/rubric was too narrow/)).toBeInTheDocument();
  });

  it('keeps an internal note readable after the public note is withdrawn', async () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ redacted: true, student_note: '', internal_note: 'Kept.' })]}
        timeZone="UTC"
        manager
        onClose={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole('tab', { name: 'Internal' }));
    expect(screen.getByText('Kept.')).toBeInTheDocument();
  });

  it('lets a manager withdraw a note that leaked', async () => {
    const onRedact = vi.fn();
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ id: 7, student_note: 'The answer is 42' })]}
        timeZone="UTC"
        manager
        onRedact={onRedact}
        onClose={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByText(/withdraw this note/i));
    expect(onRedact).toHaveBeenCalledWith(7);
  });

  it('offers no withdraw control on an already-withdrawn note', () => {
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry({ redacted: true, student_note: '' })]}
        timeZone="UTC"
        manager
        onRedact={vi.fn()}
        onClose={vi.fn()}
      />,
    );
    expect(screen.queryByText(/withdraw this note/i)).not.toBeInTheDocument();
  });

  it('says so when there is nothing recorded', () => {
    render(
      <ChangelogModal title="Recursion" entries={[]} timeZone="UTC" onClose={vi.fn()} />,
    );
    expect(screen.getByText(/no changes have been recorded/i)).toBeInTheDocument();
  });

  it('closes on the close button', async () => {
    const onClose = vi.fn();
    render(
      <ChangelogModal
        title="Recursion"
        entries={[entry()]}
        timeZone="UTC"
        onClose={onClose}
      />,
    );
    await userEvent.click(screen.getByLabelText('Close'));
    expect(onClose).toHaveBeenCalled();
  });
});
