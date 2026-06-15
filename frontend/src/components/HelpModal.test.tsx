import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

import { HelpModal } from './HelpModal';

describe('HelpModal', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
  });

  it('renders the requested topic content', () => {
    render(<HelpModal topicId="pair-coding" onClose={() => {}} />);
    expect(screen.getByRole('dialog', { name: /help: pair coding/i })).toBeInTheDocument();
    // body heading from pair-coding.md
    expect(screen.getByRole('heading', { name: /pair coding/i })).toBeInTheDocument();
  });

  it('calls onClose when the close button is clicked', async () => {
    const onClose = vi.fn();
    render(<HelpModal topicId="ta-office-hours" onClose={onClose} />);
    await userEvent.click(screen.getByRole('button', { name: /close help/i }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('"Open full help" closes the modal and navigates to the help page section', async () => {
    const onClose = vi.fn();
    render(<HelpModal topicId="broken-code" onClose={onClose} />);
    await userEvent.click(screen.getByRole('button', { name: /open full help/i }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith('help', { section: 'broken-code' });
  });
});
