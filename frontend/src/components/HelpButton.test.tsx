import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));

import { HelpButton } from './HelpButton';

describe('HelpButton', () => {
  it('does not render the modal until clicked', () => {
    render(<HelpButton topicId="mentor-chat" />);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('opens the help modal for its topic when clicked', async () => {
    render(<HelpButton topicId="mentor-chat" />);
    await userEvent.click(screen.getByRole('button', { name: /help for this page/i }));
    expect(screen.getByRole('dialog', { name: /help: mentor chat/i })).toBeInTheDocument();
  });

  it('closes the modal again', async () => {
    render(<HelpButton topicId="mentor-chat" />);
    await userEvent.click(screen.getByRole('button', { name: /help for this page/i }));
    await userEvent.click(screen.getByRole('button', { name: /close help/i }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
