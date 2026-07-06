import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
  exercise: { id: 9, title: 'Loops Drill' },
  session_kind: 'student',
  transcript_messages: [
    { role: 'user', content: 'I am stuck on loop tracing', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'Try tracing the loop.', ts: '2024-06-15T10:01:00Z' },
  ],
  code_history: [
    { language: 'python', content: 'print("hello")', ts: '2024-06-15T10:01:00Z', args: '--demo' },
  ],
  highlight_candidates: ['loop tracing'],
  summary_text: 'Student needed help with loop tracing.',
};

const pairPayload = {
  ...payload,
  conv_id: 'pair-1',
  session_kind: 'pair_coder',
  exercise: { id: 9, title: 'Split Words' },
};

const multiSnapshotPayload = {
  conv_id: 'pair-2',
  user_id: '7',
  exercise_id: 9,
  exercise: { id: 9, title: 'Split Words' },
  session_kind: 'pair_coder',
  transcript_messages: [
    { role: 'user', content: 'first attempt', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'reply one', ts: '2024-06-15T10:01:00Z' },
    { role: 'user', content: 'second attempt', ts: '2024-06-15T10:02:00Z' },
    { role: 'assistant', content: 'reply two', ts: '2024-06-15T10:03:00Z' },
  ],
  code_history: [
    { language: 'python', content: 'first_snapshot = 1', ts: '2024-06-15T10:00:00Z' },
    { language: 'python', content: 'second_snapshot = 2', ts: '2024-06-15T10:02:00Z' },
  ],
  highlight_candidates: [],
  summary_text: null,
};

const brokenCodePayload = {
  conv_id: 'broken-1',
  user_id: '7',
  exercise_id: 9,
  exercise: { id: 9, title: 'Fix the Bug' },
  session_kind: 'broken_code',
  transcript_messages: [
    { role: 'user', content: 'here is my fix', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'Good thinking on the bug.', ts: '2024-06-15T10:01:00Z' },
  ],
  code_history: [
    { language: 'python', content: 'def fixed(): return 42', ts: '2024-06-15T10:00:00Z' },
  ],
  highlight_candidates: [],
  summary_text: null,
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

  it('renders transcript and summary tabs from one payload', async () => {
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

    expect(await screen.findByText('I am stuck on loop tracing')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Session Summary' }));
    expect(screen.getByText('Student needed help with loop tracing.')).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Learning Profile' })).not.toBeInTheDocument();
  });

  it('renders a read-only replay layout and runs selected code snapshots', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('/run-code')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            exit_code: 0,
            lines: [
              { stream: 'stdin', text: 'python3 solution.py --demo' },
              { stream: 'stdout', text: 'hello\n' },
            ],
          }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(payload),
      });
    });

    render(
      <EvidenceModal
        convId="conv-1"
        userId="7"
        initialTab="transcript"
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByText('print')).toBeInTheDocument();
    expect(screen.queryByPlaceholderText(/type a message/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Run' }));

    expect(await screen.findByText('python3 solution.py --demo')).toBeInTheDocument();
    expect(screen.getByText('hello')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/manager/analytics/evidence/conv-1/run-code'),
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ snapshot_index: 0 }),
      }),
    );
  });

  it('jumps the code panel to the snapshot as of a clicked message and selects it', async () => {
    const user = userEvent.setup();
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(multiSnapshotPayload),
    });

    const { container } = render(
      <EvidenceModal convId="pair-2" userId="7" initialTab="transcript" onClose={vi.fn()} />,
    );

    // Defaults to the latest snapshot.
    expect(await screen.findByText('Current')).toBeInTheDocument();

    // Clicking the first (earlier) message resolves to the first snapshot.
    await user.click(screen.getByText('first attempt'));
    await waitFor(() => expect(screen.getByText('Step 1 of 2')).toBeInTheDocument());
    const selected = container.querySelector('.msg-row.selected');
    expect(selected?.textContent).toContain('first attempt');

    // A later message with no exact snapshot still resolves to the latest at-or-before it.
    await user.click(screen.getByText('reply two'));
    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());
  });

  it('renders code replay for a broken-code session', async () => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(brokenCodePayload),
    });

    render(
      <EvidenceModal convId="broken-1" userId="7" initialTab="transcript" onClose={vi.fn()} />,
    );

    expect(await screen.findByRole('button', { name: 'Run' })).toBeInTheDocument();
    expect(screen.getByText('fixed')).toBeInTheDocument();
    expect(screen.getByText('Debugging Coach')).toBeInTheDocument();
  });

  it('highlights transcript messages that match a quote or evidence candidate', async () => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(payload),
    });

    const { container } = render(
      <EvidenceModal
        convId="conv-1"
        userId="7"
        initialTab="transcript"
        quote="stuck on loop"
        onClose={vi.fn()}
      />,
    );

    await screen.findByText('I am stuck on loop tracing');
    const selected = container.querySelector('.msg-row.selected');
    expect(selected).not.toBeNull();
    expect(selected?.textContent).toContain('I am stuck on loop tracing');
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

    await screen.findByText('I am stuck on loop tracing');
    await user.click(screen.getByRole('button', { name: 'Close evidence' }));

    expect(onClose).toHaveBeenCalledOnce();
  });

  it('does not close when a resize drag ends on the backdrop', async () => {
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

    await screen.findByText('I am stuck on loop tracing');
    const dialog = screen.getByRole('dialog');
    const overlay = dialog.parentElement as HTMLElement;

    // Grabbing the resize corner starts the gesture on the dialog. Shrinking the
    // modal lands the mouse-up on the backdrop, so the browser fires a click on
    // the overlay (the common ancestor). That must not close the modal.
    fireEvent.mouseDown(dialog);
    fireEvent.click(overlay);

    expect(onClose).not.toHaveBeenCalled();
  });

  it('closes when a click both starts and ends on the backdrop', async () => {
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

    await screen.findByText('I am stuck on loop tracing');
    const overlay = screen.getByRole('dialog').parentElement as HTMLElement;

    fireEvent.mouseDown(overlay);
    fireEvent.click(overlay);

    expect(onClose).toHaveBeenCalledOnce();
  });

  it('loads hidden test debug artifacts for pair-coding evidence', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('/hidden-test-runs')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            conv_id: 'pair-1',
            runs: [
              {
                id: 1,
                run_uid: 'htr-1',
                exercise: { id: 9, title: 'Split Words', slug: 'split-words' },
                user_id: '7',
                code_snapshot: 'def split_words(text):\n    return text.split()',
                test_code: 'assert split_words("a  b") == ["a", "b"]',
                stdout: '',
                stderr: 'AssertionError: Expected repeated spaces to be ignored.',
                exit_code: 1,
                status: 'failed',
                created_at: '2026-05-10T12:00:00+00:00',
              },
            ],
          }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(pairPayload),
      });
    });

    render(
      <EvidenceModal
        convId="pair-1"
        userId="7"
        initialTab="transcript"
        onClose={vi.fn()}
      />,
    );

    await screen.findByText('I am stuck on loop tracing');
    await user.click(screen.getByRole('tab', { name: 'Hidden Tests' }));

    expect(await screen.findByLabelText('Hidden test runs')).toBeInTheDocument();
    expect(screen.getByText('failed - exit 1')).toBeInTheDocument();
    expect(screen.getByText('split-words')).toBeInTheDocument();
    expect(screen.getByText(/def split_words/)).toBeInTheDocument();
    expect(screen.getByText(/Expected repeated spaces/)).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/manager/analytics/evidence/pair-1/hidden-test-runs'),
      expect.objectContaining({
        headers: { Authorization: 'Bearer manager-token' },
      }),
    );
  });

  it('source="self" reads the student\'s own-session endpoint', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(payload) });

    render(
      <EvidenceModal
        convId="conv-1"
        userId="alice"
        initialTab="transcript"
        source="self"
        onClose={vi.fn()}
      />,
    );

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/me/conversations/conv-1/evidence'),
        expect.anything(),
      ),
    );
    // Manager analytics endpoints are never touched in self mode.
    expect(mockFetch).not.toHaveBeenCalledWith(
      expect.stringContaining('/manager/analytics/evidence'),
      expect.anything(),
    );
  });

  it('source="self" hides the hidden-tests tab for pair sessions', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(pairPayload) });

    render(
      <EvidenceModal
        convId="pair-1"
        userId="alice"
        initialTab="transcript"
        source="self"
        onClose={vi.fn()}
      />,
    );

    await screen.findByText('I am stuck on loop tracing');
    expect(screen.queryByRole('tab', { name: 'Hidden Tests' })).not.toBeInTheDocument();
  });
});
