import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../../lib/protocol';
import { makeHistorySnapshot, makeHistoryMessage } from '../../test/fixtures';

let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
let mockStatus: 'connecting' | 'connected' | 'disconnected' = 'connected';
const mockOnOpen = (h: () => void) => { h(); return () => {}; };

vi.mock('../../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: mockStatus, send: mockSend, onOpen: mockOnOpen };
  },
}));

const { mockGetMentorForParent } = vi.hoisted(() => ({
  mockGetMentorForParent: vi.fn((_p: string) => 'mentor-conv-1'),
}));

vi.mock('../../lib/convId', () => ({
  getOrCreateMentorConvIdForParent: (p: string) => Promise.resolve(mockGetMentorForParent(p)),
}));

vi.mock('../../lib/auth', () => ({ getToken: () => 'test-token' }));

import { MentorModal } from './MentorModal';

beforeEach(() => {
  mockSend.mockClear();
  mockGetMentorForParent.mockClear();
  mockStatus = 'connected';
});

describe('MentorModal', () => {
  it('resolves the conv id and joins with the parent code snapshot', async () => {
    render(
      <MentorModal
        parentConvId="pair-1"
        liveCode={{ language: 'python', content: 'print(1)' }}
        onClose={() => {}}
      />,
    );

    expect(mockGetMentorForParent).toHaveBeenCalledWith('pair-1');
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith({
        type: 'join',
        conv_id: 'mentor-conv-1',
        is_popup: true,
        parent_conv_id: 'pair-1',
        parent_code: 'print(1)',
        parent_code_language: 'python',
      }),
    );
  });

  it('sends null code fields when no live code is supplied', async () => {
    render(<MentorModal parentConvId="office_hours-1" liveCode={null} onClose={() => {}} />);

    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ parent_code: null, parent_code_language: null }),
      ),
    );
  });

  it('renders seeded history once the snapshot arrives', async () => {
    render(<MentorModal parentConvId="pair-1" onClose={() => {}} />);
    await screen.findByRole('dialog', { name: 'Mentor chat' });

    act(() => {
      capturedOnMessage(
        makeHistorySnapshot('mentor-conv-1', [
          makeHistoryMessage({ role: 'assistant', content: 'How can I help?' }),
        ]),
      );
    });

    expect(await screen.findByText('How can I help?')).toBeInTheDocument();
  });

  it('calls onClose when the close button is clicked', async () => {
    const onClose = vi.fn();
    render(<MentorModal parentConvId="pair-1" onClose={onClose} />);
    await screen.findByRole('dialog', { name: 'Mentor chat' });

    await userEvent.click(screen.getByRole('button', { name: 'Close mentor chat' }));
    expect(onClose).toHaveBeenCalled();
  });

  it('calls onClose when Escape is pressed', async () => {
    const onClose = vi.fn();
    render(<MentorModal parentConvId="pair-1" onClose={onClose} />);
    await screen.findByRole('dialog', { name: 'Mentor chat' });

    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('shows a reconnecting indicator when the socket is not connected', async () => {
    mockStatus = 'connecting';
    render(<MentorModal parentConvId="pair-1" onClose={() => {}} />);
    expect(await screen.findByText('Reconnecting…')).toBeInTheDocument();
  });
});
