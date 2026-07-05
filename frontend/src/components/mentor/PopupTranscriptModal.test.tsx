import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PopupTranscriptModal } from './PopupTranscriptModal';

const mockAuthedFetch = vi.fn();
vi.mock('../../lib/auth', () => ({
  authedFetch: (...args: unknown[]) => mockAuthedFetch(...args),
}));

beforeEach(() => {
  mockAuthedFetch.mockReset();
});

describe('PopupTranscriptModal', () => {
  it('fetches the popup transcript and renders it read-only (no input)', async () => {
    mockAuthedFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve([
        { role: 'user', content: 'What is recursion?', ts: 't1' },
        { role: 'assistant', content: 'It calls itself.', ts: 't2' },
      ]),
    });
    render(<PopupTranscriptModal convId="mentor-pop-1" onClose={() => {}} />);

    await waitFor(() => expect(screen.getByText('It calls itself.')).toBeInTheDocument());
    expect(screen.getByText('What is recursion?')).toBeInTheDocument();
    expect(mockAuthedFetch).toHaveBeenCalledWith('/me/conversations/mentor-pop-1/messages');
    // Read-only: no chat input.
    expect(screen.queryByPlaceholderText(/message/i)).not.toBeInTheDocument();
  });

  it('shows an error when the transcript cannot be loaded', async () => {
    mockAuthedFetch.mockResolvedValue({ ok: false, status: 403, json: () => Promise.resolve({}) });
    render(<PopupTranscriptModal convId="mentor-pop-x" onClose={() => {}} />);
    await waitFor(() => expect(screen.getByText(/could not be loaded/i)).toBeInTheDocument());
  });

  it('calls onClose when the close button is clicked', async () => {
    const user = userEvent.setup();
    mockAuthedFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve([]) });
    const onClose = vi.fn();
    render(<PopupTranscriptModal convId="mentor-pop-1" onClose={onClose} />);
    await user.click(screen.getByRole('button', { name: /close mentor chat/i }));
    expect(onClose).toHaveBeenCalled();
  });
});
