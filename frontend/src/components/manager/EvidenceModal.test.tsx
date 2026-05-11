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
  profile_text: '**Prefers** concrete examples.',
};

const pairPayload = {
  ...payload,
  conv_id: 'pair-1',
  session_kind: 'pair_coder',
  exercise: { id: 9, title: 'Split Words' },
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

    expect(await screen.findByText('I am stuck on loop tracing')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Session Summary' }));
    expect(screen.getByText('Student needed help with loop tracing.')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Learning Profile' }));
    expect(screen.getByText('Prefers')).toBeInTheDocument();
    expect(screen.getByText('concrete examples.')).toBeInTheDocument();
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
});
