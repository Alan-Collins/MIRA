import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EvidenceModal } from './EvidenceModal';

vi.mock('../../lib/auth', () => ({
  getToken: () => 'manager-token',
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

const payload = {
  conv_id: 'conv-1',
  user_id: '7',
  exercise_id: 9,
  session_kind: 'mentor_standalone',
  transcript_messages: [
    { role: 'user', content: 'I am stuck', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'Try tracing the loop.', ts: '2024-06-15T10:01:00Z' },
  ],
  summary_text: 'Student needed help with loop tracing.',
  profile_text: 'Prefers concrete examples.',
};

describe('EvidenceModal', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    vi.stubGlobal('fetch', mockFetch);
  });

  it('fetches evidence with manager auth and renders the requested initial tab', async () => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(payload),
    });

    render(
      <EvidenceModal
        convId="conv-1"
        userId="7"
        initialTab="summary"
        onClose={vi.fn()}
      />,
    );

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/manager/analytics/evidence/conv-1'),
        expect.objectContaining({
          headers: { Authorization: 'Bearer manager-token' },
        }),
      ),
    );

    expect(await screen.findByText('Student needed help with loop tracing.')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Session Summary' })).toHaveAttribute('aria-selected', 'true');
  });

  it('renders transcript, summary, and learning profile tabs from one payload', async () => {
    const user = userEvent.setup();
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(payload),
    });

    render(
      <EvidenceModal
        convId="conv-1"
        userId="7"
        initialTab="transcript"
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByText('I am stuck')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Session Summary' }));
    expect(screen.getByText('Student needed help with loop tracing.')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Learning Profile' }));
    expect(screen.getByText('Prefers concrete examples.')).toBeInTheDocument();
  });

  it('closes with no side effects', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(payload),
    });

    render(
      <EvidenceModal
        convId="conv-1"
        userId="7"
        initialTab="transcript"
        onClose={onClose}
      />,
    );

    await screen.findByText('I am stuck');
    await user.click(screen.getByRole('button', { name: 'Close evidence' }));

    expect(onClose).toHaveBeenCalledOnce();
  });
});
