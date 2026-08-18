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

const aidevPayload = {
  conv_id: 'aidev-1',
  user_id: '7',
  exercise_id: 9,
  exercise: { id: 9, title: 'Sequence stats' },
  session_kind: 'ai_assisted_dev',
  transcript_messages: [
    { role: 'user', content: 'Build a tool that counts sequences.', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'Built it — try --help.', ts: '2024-06-15T10:01:00Z' },
  ],
  code_history: [],
  probe_runs: [
    {
      seq: 1,
      script: 'seqstat reads.fa',
      args: '',
      exit_code: 0,
      stdout: '4 sequences\n',
      stderr: '',
      created_at: '2024-06-15T10:02:00Z',
    },
    {
      seq: 2,
      script: 'seqstat empty.fa',
      args: '',
      exit_code: 1,
      stdout: '',
      stderr: 'ValueError: empty sequence\n',
      created_at: '2024-06-15T10:05:00Z',
    },
  ],
  highlight_candidates: [],
  summary_text: null,
};

const predictRunPayload = {
  conv_id: 'predict-1',
  user_id: '7',
  exercise_id: 12,
  exercise: { id: 12, title: 'Trace the output' },
  session_kind: 'predict_run',
  transcript_messages: [
    { role: 'user', content: 'it prints 4', ts: '2024-06-15T10:00:00Z' },
    { role: 'assistant', content: 'Right — and why?', ts: '2024-06-15T10:01:00Z' },
    { role: 'user', content: 'prints hi', ts: '2024-06-15T10:02:00Z' },
  ],
  code_history: [],
  predict_run_items: [
    {
      item_uid: 'aaa1',
      language: 'python',
      code: 'print(2 + 2)',
      question: 'What does this print?',
      ts: '2024-06-15T10:00:00Z',
      output: '4',
    },
    {
      item_uid: 'bbb2',
      language: 'bash',
      code: 'echo hi',
      question: 'And this one?',
      ts: '2024-06-15T10:02:00Z',
      output: null,
    },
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

  // Opened from a count cell, the modal is one of a set: the students behind
  // "7 mastered". Paging is what makes the roster readable — closing and
  // reopening per student is the behaviour this replaces.
  describe('roster pager', () => {
    function renderPaged(overrides: Partial<{ position: number; total: number }> = {}) {
      const onPrev = vi.fn();
      const onNext = vi.fn();
      const onBackToList = vi.fn();
      mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(payload) });
      render(
        <EvidenceModal
          convId="conv-1"
          userId="7"
          initialTab="transcript"
          onClose={vi.fn()}
          pager={{
            position: overrides.position ?? 2,
            total: overrides.total ?? 5,
            label: 'Alice',
            title: 'Mastered — Tuple mutability',
            onPrev,
            onNext,
            onBackToList,
          }}
        />,
      );
      return { onPrev, onNext, onBackToList };
    }

    it('shows where in the set this transcript sits', async () => {
      renderPaged();
      expect(await screen.findByText('2 of 5')).toBeInTheDocument();
      expect(screen.getByText('Alice')).toBeInTheDocument();
      expect(
        screen.getByRole('button', { name: /Mastered — Tuple mutability/ }),
      ).toBeInTheDocument();
    });

    it('steps through the set without closing', async () => {
      const { onPrev, onNext } = renderPaged();
      await userEvent.click(await screen.findByRole('button', { name: 'Previous student' }));
      await userEvent.click(screen.getByRole('button', { name: 'Next student' }));
      expect(onPrev).toHaveBeenCalledTimes(1);
      expect(onNext).toHaveBeenCalledTimes(1);
    });

    it('stops at both ends of the set', async () => {
      renderPaged({ position: 1, total: 1 });
      expect(await screen.findByRole('button', { name: 'Previous student' })).toBeDisabled();
      expect(screen.getByRole('button', { name: 'Next student' })).toBeDisabled();
    });

    it('goes back to the roster it was opened from', async () => {
      const { onBackToList } = renderPaged();
      await userEvent.click(
        await screen.findByRole('button', { name: /Mastered — Tuple mutability/ }),
      );
      expect(onBackToList).toHaveBeenCalledTimes(1);
    });

    it('shows no pager when the modal was opened from a single link', async () => {
      mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(payload) });
      render(
        <EvidenceModal convId="conv-1" userId="7" initialTab="transcript" onClose={vi.fn()} />,
      );
      await screen.findByRole('tab', { name: 'Transcript' });
      expect(screen.queryByRole('button', { name: 'Next student' })).toBeNull();
    });
  });

  it('drops a transcript turn whose only content was the code rider', async () => {
    // The server strips the rider; a code change sent with no commentary is
    // then an empty turn, and an empty bubble is noise beside the code pane.
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({
        ...payload,
        transcript_messages: [
          { role: 'user', content: 'I am stuck on loop tracing', ts: '2024-06-15T10:00:00Z' },
          { role: 'user', content: '   ', ts: '2024-06-15T10:00:30Z' },
          { role: 'assistant', content: 'Try tracing the loop.', ts: '2024-06-15T10:01:00Z' },
        ],
      }),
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
    const transcript = screen.getByLabelText('Transcript');
    expect(transcript.querySelectorAll('.msg-row')).toHaveLength(2);
  });

  it('replays a predict_run session against its snippets and recorded output', async () => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(predictRunPayload),
    });

    render(
      <EvidenceModal
        convId="predict-1"
        userId="7"
        initialTab="transcript"
        onClose={vi.fn()}
      />,
    );

    // Opens on the last snippet the student reached.
    expect(await screen.findByText('Snippet 2 of 2 — And this one?')).toBeInTheDocument();
    // Never run, so the terminal is empty rather than showing the previous run.
    expect(screen.queryByText('4')).not.toBeInTheDocument();
    // The reveal is replayed, not re-run — no Run button to press.
    expect(screen.queryByRole('button', { name: 'Run' })).not.toBeInTheDocument();
  });

  it('rewinds the snippet pane to the item a clicked transcript turn belongs to', async () => {
    const user = userEvent.setup();
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(predictRunPayload),
    });

    render(
      <EvidenceModal
        convId="predict-1"
        userId="7"
        initialTab="transcript"
        onClose={vi.fn()}
      />,
    );

    await user.click(await screen.findByText('it prints 4'));

    expect(screen.getByText('Snippet 1 of 2 — What does this print?')).toBeInTheDocument();
    // That snippet's recorded reveal is what the student saw at the time.
    expect(screen.getByText(/^4$/)).toBeInTheDocument();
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

  // Most of an ai_assisted_dev session happens in the probe editor: the
  // student characterises a tool they cannot read by running it. A review
  // showing only the transcript shows almost none of the work.
  it('replays the probe scripts and their recorded output', async () => {
    const user = userEvent.setup();
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(aidevPayload) });

    const { container } = render(
      <EvidenceModal convId="aidev-1" userId="7" initialTab="transcript" onClose={vi.fn()} />,
    );
    // The script is syntax-highlighted into per-token elements, so read the
    // panel rather than querying for a whole line of text.
    const script = () => container.querySelector('.navigator-code-panel')?.textContent ?? '';

    // Opens on the last probe, which is where the session got to.
    await waitFor(() => expect(script()).toContain('seqstat empty.fa'));
    expect(screen.getByText(/ValueError: empty sequence/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Back' }));
    await waitFor(() => expect(script()).toContain('seqstat reads.fa'));
    expect(screen.getByText(/4 sequences/)).toBeInTheDocument();
    expect(screen.queryByText(/ValueError/)).not.toBeInTheDocument();
  });

  it('does not offer to re-run a probe', async () => {
    // The replay sandbox has no tool installed — the AI's code is not
    // reinstated — so a Run button could only ever print "command not found".
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(aidevPayload) });

    render(
      <EvidenceModal convId="aidev-1" userId="7" initialTab="transcript" onClose={vi.fn()} />,
    );

    expect(await screen.findByText(/Probe 2 of 2 — exit 1/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Run' })).not.toBeInTheDocument();
  });

  it('still shows the transcript beside the probes', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(aidevPayload) });

    render(
      <EvidenceModal convId="aidev-1" userId="7" initialTab="transcript" onClose={vi.fn()} />,
    );

    expect(await screen.findByText('Build a tool that counts sequences.')).toBeInTheDocument();
    expect(screen.getByText('Built it — try --help.')).toBeInTheDocument();
  });

  it('gives a manager the tool source and the decision timeline', async () => {
    const user = userEvent.setup();
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({
        ...aidevPayload,
        tool_versions: [
          { ts: '2024-06-15T10:01:00Z', language: 'python', content: 'SECRET = 1' },
          { ts: '2024-06-15T10:06:00Z', language: 'python', content: 'SECRET = 2' },
        ],
        decision_timeline: [
          {
            ts: '2024-06-15T10:01:00Z',
            entries: [{ point_uid: 'dp_1', reading: 'cheapest', pinned_by_student: false }],
            open_uids: ['dp_1'],
          },
          {
            ts: '2024-06-15T10:06:00Z',
            entries: [{ point_uid: 'dp_1', reading: 'counts partial', pinned_by_student: true }],
            open_uids: [],
          },
        ],
      }),
    });

    render(
      <EvidenceModal convId="aidev-1" userId="7" initialTab="transcript" onClose={vi.fn()} />,
    );

    await user.click(await screen.findByRole('tab', { name: 'Tool & Decisions' }));
    expect(screen.getByText('SECRET = 2')).toBeInTheDocument();
    expect(screen.getByText(/counts partial/)).toBeInTheDocument();
    expect(screen.getByText(/1 of 1 still open/)).toBeInTheDocument();
    expect(screen.getByText(/all pinned/i)).toBeInTheDocument();
  });

  it('offers no tool tab to a student reviewing their own session', async () => {
    // The payload simply does not carry it — but the tab must not appear even
    // if a future payload did, since this is the one thing the exercise hides.
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(aidevPayload) });

    render(
      <EvidenceModal
        convId="aidev-1" userId="alice" initialTab="transcript" source="self" onClose={vi.fn()}
      />,
    );

    await screen.findByText('Build a tool that counts sequences.');
    expect(screen.queryByRole('tab', { name: 'Tool & Decisions' })).not.toBeInTheDocument();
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
