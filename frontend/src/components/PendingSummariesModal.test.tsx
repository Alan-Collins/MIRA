import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect, vi } from 'vitest';
import { PendingSummariesModal, type PendingSummary } from './PendingSummariesModal';

const ITEMS: PendingSummary[] = [
  {
    conv_id: 'broken-code-12-1754061234',
    kind: 'broken_code',
    exercise_title: 'Debugging a Recursive Tree Walk',
    ended_at: '2026-08-01T14:32:00',
  },
  {
    conv_id: 'office_hours-7-0-1754050000',
    kind: 'student',
    exercise_title: 'In-silico PCR',
    ended_at: '2026-08-01T11:05:00',
  },
];

function renderModal(overrides: Partial<React.ComponentProps<typeof PendingSummariesModal>> = {}) {
  const props = {
    items: ITEMS,
    onOpen: vi.fn(),
    onClose: vi.fn(),
    ...overrides,
  };
  render(<PendingSummariesModal {...props} />);
  return props;
}

describe('PendingSummariesModal', () => {
  it('leads each row with the exercise title', () => {
    renderModal();
    expect(screen.getByText('Debugging a Recursive Tree Walk')).toBeInTheDocument();
    expect(screen.getByText('In-silico PCR')).toBeInTheDocument();
  });

  it('shows a friendly session type, not the raw kind', () => {
    renderModal();
    expect(screen.getByText(/Broken Code/)).toBeInTheDocument();
    expect(screen.getByText(/TA Office Hours/)).toBeInTheDocument();
    expect(screen.queryByText(/broken_code/)).toBeNull();
  });

  it('falls back to the type label when an exercise has no title', () => {
    renderModal({
      items: [{ conv_id: 'pair-1', kind: 'pair_coder', exercise_title: null, ended_at: null }],
    });
    expect(screen.getAllByText(/Pair Coding/).length).toBeGreaterThan(0);
  });

  it('opens the read-only view for the clicked session', async () => {
    const props = renderModal();
    await userEvent.click(screen.getByText('In-silico PCR'));
    expect(props.onOpen).toHaveBeenCalledWith('office_hours-7-0-1754050000');
  });

  it('does not put the conv_id in the row body', () => {
    // It is an internal routing key; the student recognises the exercise.
    renderModal();
    expect(screen.queryByText(/broken-code-12-1754061234/)).toBeNull();
  });

  it('offers the session id via a copy action for support', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    renderModal();
    const copyButtons = screen.getAllByRole('button', { name: /copy session id/i });
    await userEvent.click(copyButtons[0]);
    expect(writeText).toHaveBeenCalledWith('broken-code-12-1754061234');
  });

  it('explains why the sessions are listed', () => {
    renderModal();
    expect(screen.getByText(/mentor/i)).toBeInTheDocument();
  });

  it('renders an empty state rather than a bare dialog', () => {
    renderModal({ items: [] });
    expect(screen.getByText(/nothing is waiting/i)).toBeInTheDocument();
  });

  it('closes on the close button', async () => {
    const props = renderModal();
    await userEvent.click(screen.getByRole('button', { name: /close/i }));
    expect(props.onClose).toHaveBeenCalled();
  });
});
