import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ConcernInbox } from './ConcernInbox';
import type { ConcernItem } from '../../views/reporting/types';

function concern(id: number, description: string): ConcernItem {
  return {
    id,
    user_id: String(id),
    username: `user${id}`,
    preferred_name: null,
    conv_id: `conv-${id}`,
    exercise_id: null,
    exercise_title: 'Drill',
    category: 'stress',
    severity: 'high',
    description,
    evidence_excerpt: 'excerpt',
    summary_text: null,
    evidence_link: 'mira://evidence?conv_id=conv-1&user_id=1&tab=transcript',
  };
}

describe('ConcernInbox', () => {
  it('renders concern rows and an empty state', () => {
    const { rerender } = render(<ConcernInbox concerns={[concern(1, 'Panic about recursion')]} onClear={() => {}} />);
    expect(screen.getByText('Panic about recursion')).toBeInTheDocument();

    rerender(<ConcernInbox concerns={[]} onClear={() => {}} />);
    expect(screen.getByText(/No evidence-backed concerns/i)).toBeInTheDocument();
  });

  it('invokes onClear with the concern id when Clear is clicked', async () => {
    const user = userEvent.setup();
    const onClear = vi.fn();
    render(<ConcernInbox concerns={[concern(7, 'Needs review')]} onClear={onClear} />);
    await user.click(screen.getByRole('button', { name: 'Clear' }));
    expect(onClear).toHaveBeenCalledWith(7);
  });
});
