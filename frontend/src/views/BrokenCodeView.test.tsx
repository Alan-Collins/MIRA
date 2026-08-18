import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import { makeHistorySnapshot, makeHistoryMessage } from '../test/fixtures';
import { BrokenCodeView } from './BrokenCodeView';

let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockOnOpen = (h: () => void) => { h(); return () => {}; };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: 'connected', send: mockSend, onOpen: mockOnOpen };
  },
}));

vi.mock('../lib/convId', () => ({
  getOrCreateConvId: () => 'broken-code-test-id',
  freshConvId: () => 'broken-code-test-id-fresh',
  getOrCreateMentorConvIdForParent: () => Promise.resolve('mentor-test-id'),
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'testuser',
  getUserRole: () => 'user',
}));

const mockFetch = vi.fn();

// CodeMirror requires ResizeObserver which jsdom doesn't provide.
beforeAll(() => {
  global.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

beforeEach(() => {
  vi.stubGlobal('fetch', mockFetch);
  mockSend.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const MOCK_EXERCISE = {
  id: 7,
  kind: 'broken_code',
  title: 'Off By One',
  description: 'sum_to(n) should return the sum of 1..n.',
  starter_code: 'def sum_to(n):\n    return sum(range(n))\n',
  starter_code_language: 'python',
  allow_student_reset: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

/**
 * Let the view's mount-time async state (the About/intro lookups) land before
 * interacting. React 19 re-applies `dangerouslySetInnerHTML` on every render, so
 * a re-render mid-click swaps the message node out from under the click.
 */
async function settle() {
  await act(async () => {});
}

function renderView() {
  return render(
    <BrokenCodeView
      routeState={{ exerciseId: 7, convId: 'broken-code-test-id', exercise: MOCK_EXERCISE }}
    />
  );
}

async function fillAndSubmitDiagnosis() {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/intended to do/i), 'Sum 1..n inclusive');
  await user.type(screen.getByLabelText(/wrong with it/i), 'range(n) stops at n-1');
  await user.type(screen.getByLabelText(/fix it/i), 'use range(1, n + 1)');
  await user.click(screen.getByRole('button', { name: /submit diagnosis/i }));
}

describe('BrokenCodeView — browser Back leaves in progress', () => {
  it('sends end_session in_progress on popstate (no confirmation modal)', () => {
    renderView();
    mockSend.mockClear();
    act(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'broken-code-test-id',
        status: 'in_progress',
      })
    );
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('BrokenCodeView — diagnosis gate', () => {
  it('shows the diagnosis form and locks the editor before submission', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot('broken-code-test-id', []));
    });

    expect(screen.getByText(/diagnose before you edit/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/intended to do/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
    // Locked editor is read-only (no edits) but still focusable/scrollable.
    const editor = screen.getByLabelText('code editor');
    expect(editor.getAttribute('aria-readonly')).toBe('true');
  });

  it('stacks the chat above the diagnosis form in a scrollable column', () => {
    const { container } = renderView();
    const rightCol = container.querySelector('.right-col') as HTMLElement;
    // The scroll-mode class drives the combined chat+form scroll container.
    expect(rightCol.classList.contains('right-col--diagnosis')).toBe(true);
    const chat = rightCol.querySelector('.chat-panel')!;
    const form = rightCol.querySelector('.diagnosis-panel')!;
    // Chat comes first (on top); the form follows it (below).
    expect(chat.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('drops the diagnosis scroll mode once the editor unlocks', () => {
    const { container } = renderView();
    act(() => {
      capturedOnMessage({ type: 'editor_unlocked', conv_id: 'broken-code-test-id' });
    });
    const rightCol = container.querySelector('.right-col') as HTMLElement;
    expect(rightCol.classList.contains('right-col--diagnosis')).toBe(false);
    expect(rightCol.querySelector('.diagnosis-panel')).toBeNull();
  });

  it('requires all three answers before enabling submit', async () => {
    renderView();
    const user = userEvent.setup();
    const submit = screen.getByRole('button', { name: /submit diagnosis/i });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText(/intended to do/i), 'Sums numbers');
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText(/wrong with it/i), 'off by one');
    await user.type(screen.getByLabelText(/fix it/i), 'fix the range');
    expect(submit).toBeEnabled();
  });

  it('submitting sends a [DIAGNOSIS] chat message but keeps the editor locked', async () => {
    renderView();
    await fillAndSubmitDiagnosis();

    const chatSends = mockSend.mock.calls
      .map(([msg]) => msg)
      .filter((m) => m.type === 'chat_message');
    expect(chatSends).toHaveLength(1);
    expect(chatSends[0].content).toMatch(/^\[DIAGNOSIS\]/);
    expect(chatSends[0].content).toContain('Sum 1..n inclusive');
    expect(chatSends[0].content).toContain('range(n) stops at n-1');
    expect(chatSends[0].content).toContain('use range(1, n + 1)');

    // The editor stays locked and the form remains available for resubmission
    // until the coach unlocks it.
    expect(screen.getByText(/diagnose before you edit/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
  });

  it('hides the [DIAGNOSIS] marker from the chat transcript but keeps the answers', async () => {
    renderView();
    await fillAndSubmitDiagnosis();

    // The submitted diagnosis is echoed into the chat without the marker line.
    expect(screen.getByText(/Intended behavior: Sum 1\.\.n inclusive/)).toBeInTheDocument();
    expect(screen.queryByText(/\[DIAGNOSIS\]/)).not.toBeInTheDocument();
  });

  it('unlocks the editor and Run only when an editor_unlocked message arrives', async () => {
    renderView();
    await fillAndSubmitDiagnosis();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();

    act(() => {
      capturedOnMessage({ type: 'editor_unlocked', conv_id: 'broken-code-test-id' });
    });

    expect(screen.queryByText(/diagnose before you edit/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^run$/i })).toBeInTheDocument();
    const editor = screen.getByLabelText('code editor');
    expect(editor.getAttribute('contenteditable')).toBe('true');
  });

  it('ignores editor_unlocked addressed to a different conversation', async () => {
    renderView();
    await fillAndSubmitDiagnosis();
    act(() => {
      capturedOnMessage({ type: 'editor_unlocked', conv_id: 'broken-code-other' });
    });
    expect(screen.getByText(/diagnose before you edit/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
  });

  it('restores the unlocked editor from a history snapshot editor_unlocked flag', () => {
    renderView();
    act(() => {
      capturedOnMessage({
        ...makeHistorySnapshot('broken-code-test-id', [
          makeHistoryMessage({ role: 'user', content: '[DIAGNOSIS]\nIntended behavior: sums\nThe bug: off by one\nProposed fix: fix range' }),
          makeHistoryMessage({ role: 'assistant', content: 'Good diagnosis — go ahead and fix it.' }),
        ]),
        editor_unlocked: true,
      });
    });

    expect(screen.queryByText(/diagnose before you edit/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^run$/i })).toBeInTheDocument();
  });

  it('keeps the editor locked when history has a diagnosis but no unlock flag', () => {
    renderView();
    act(() => {
      capturedOnMessage(
        makeHistorySnapshot('broken-code-test-id', [
          makeHistoryMessage({ role: 'user', content: '[DIAGNOSIS]\nIntended behavior: sums\nThe bug: wrong guess\nProposed fix: nope' }),
          makeHistoryMessage({ role: 'assistant', content: 'Not quite — try tracing the loop.' }),
        ])
      );
    });

    // A submitted-but-wrong diagnosis must not unlock; marker is hidden from chat.
    expect(screen.getByText(/diagnose before you edit/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/\[DIAGNOSIS\]/)).not.toBeInTheDocument();
  });

  it('seeds the editor with the buggy starter code from code_update', () => {
    renderView();
    act(() => {
      capturedOnMessage({
        type: 'code_update',
        filename: 'solution.py',
        language: 'python',
        content: MOCK_EXERCISE.starter_code,
      });
    });
    // Syntax highlighting splits the line across token spans, so assert on the
    // editor's concatenated textContent rather than a single text node.
    expect(document.querySelector('.cm-content')?.textContent).toContain('sum(range(n))');
  });

  it('labels coach replies with the Debugging Coach sender', () => {
    renderView();
    act(() => {
      capturedOnMessage({
        type: 'chat_message',
        conv_id: 'broken-code-test-id',
        sender: 'Debugging Coach',
        content: 'Read the code first.',
        timestamp: '2026-01-01T00:00:01Z',
      });
    });
    expect(screen.getByText('Debugging Coach')).toBeInTheDocument();
    expect(screen.getByText('Read the code first.')).toBeInTheDocument();
  });
});

describe('BrokenCodeView — streamed replies (chat_chunk / chat_done)', () => {
  it('accumulates chat_chunk deltas into a single growing bubble', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Let me ' });
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'think.' });
    });
    expect(screen.getByText('Let me think.')).toBeInTheDocument();
    expect(screen.getAllByText('Debugging Coach')).toHaveLength(1);
  });

  it('suppresses the typing indicator once the first chunk arrives', () => {
    renderView();
    act(() => {
      capturedOnMessage(
        makeHistorySnapshot('broken-code-test-id', [
          makeHistoryMessage({ role: 'user', content: '[DIAGNOSIS] something' }),
        ])
      );
    });
    expect(screen.getByLabelText('Waiting for reply')).toBeInTheDocument();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Looking' });
    });
    expect(screen.queryByLabelText('Waiting for reply')).not.toBeInTheDocument();
  });

  it('chat_done finalizes the bubble so a later chunk starts a new one', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'First reply' });
      capturedOnMessage({ type: 'chat_done', conv_id: 'broken-code-test-id', ts: '2026-06-12T00:00:01Z' });
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Second reply' });
    });
    expect(screen.getByText('First reply')).toBeInTheDocument();
    expect(screen.getByText('Second reply')).toBeInTheDocument();
    expect(screen.getAllByText('Debugging Coach')).toHaveLength(2);
  });

  it('a reset chunk discards the pending bubble (tool-use preamble)', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Running the hidden tests' });
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: '', reset: true });
    });
    expect(screen.queryByText('Running the hidden tests')).not.toBeInTheDocument();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Tests pass now.' });
      capturedOnMessage({ type: 'chat_done', conv_id: 'broken-code-test-id', ts: '2026-06-12T00:00:02Z' });
    });
    expect(screen.getByText('Tests pass now.')).toBeInTheDocument();
    expect(screen.getAllByText('Debugging Coach')).toHaveLength(1);
  });

  it('ignores chunks addressed to a different conversation', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-other', sender: 'Debugging Coach', delta: 'not for us' });
    });
    expect(screen.queryByText('not for us')).not.toBeInTheDocument();
  });
});

describe('BrokenCodeView — message click to code snapshot', () => {
  it('clicking a message jumps the editor to the snapshot as of that message', async () => {
    const user = userEvent.setup();
    renderView();
    act(() => {
      capturedOnMessage({
        ...makeHistorySnapshot(
          'broken-code-test-id',
          [
            makeHistoryMessage({ role: 'assistant', content: 'first version', ts: '2024-01-01T00:00:01.000Z' }),
            makeHistoryMessage({ role: 'assistant', content: 'second version', ts: '2024-01-01T00:00:02.000Z' }),
          ],
          [
            { language: 'python', content: 'x = 1', ts: '2024-01-01T00:00:01.000Z' },
            { language: 'python', content: 'x = 2', ts: '2024-01-01T00:00:02.000Z' },
          ],
        ),
      });
    });

    // Editor defaults to the latest snapshot (2 of 2).
    await waitFor(() => expect(screen.getByText('2 / 2')).toBeInTheDocument());
    await settle();

    await user.click(screen.getByText('first version'));
    await waitFor(() => expect(screen.getByText('1 / 2')).toBeInTheDocument());
  });

  it('rewinds to the starter snapshot when the opening message is clicked (resumed session)', async () => {
    const user = userEvent.setup();
    renderView();
    const starter = MOCK_EXERCISE.starter_code;
    const edited = 'def sum_to(n):\n    return sum(range(n + 1))\n';
    act(() => {
      // Resume: the server replays history with the starter prepended as snapshot
      // 0 (ts at the opening message), then re-sends the latest code.
      capturedOnMessage(
        makeHistorySnapshot(
          'broken-code-test-id',
          [
            makeHistoryMessage({ role: 'assistant', content: 'Read the code first.', ts: '2024-01-01T00:00:00.000Z' }),
            makeHistoryMessage({ role: 'user', content: 'fixed it', ts: '2024-01-01T00:00:01.000Z' }),
          ],
          [
            { language: 'python', content: starter, ts: '2024-01-01T00:00:00.000Z' },
            { language: 'python', content: edited, ts: '2024-01-01T00:00:01.000Z' },
          ],
        ),
      );
      capturedOnMessage({ type: 'code_update', filename: 'solution.py', language: 'python', content: edited });
    });

    // The replayed code_update repeats the latest edit — it must not duplicate it.
    await waitFor(() => expect(screen.getByText('2 / 2')).toBeInTheDocument());
    await settle();

    // Clicking the coach's opening message rewinds the editor to the starter code.
    await user.click(screen.getByText('Read the code first.'));
    await waitFor(() => expect(screen.getByText('1 / 2')).toBeInTheDocument());
  });
});

describe('BrokenCodeView — phone layout', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    window.matchMedia = vi.fn().mockReturnValue({
      matches: true,
      media: '(max-width: 700px)',
      addEventListener: () => {},
      removeEventListener: () => {},
    }) as unknown as typeof window.matchMedia;
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it('renders a Chat|Code|Terminal toggle and shows the chat panel by default', () => {
    const { container } = renderView();
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Code' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Terminal' })).toBeInTheDocument();
    // Chat active by default: left-col hidden, chat (in .right-col) visible.
    expect(container.querySelector('.left-col')!.classList.contains('hidden')).toBe(true);
    expect((container.querySelector('.right-col') as HTMLElement).style.display).toBe('flex');
  });

  it('switches to the code panel when the Code toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = renderView();
    await user.click(screen.getByRole('button', { name: 'Code' }));
    const leftCol = container.querySelector('.left-col')!;
    expect(leftCol.classList.contains('hidden')).toBe(false);
    expect(leftCol.classList.contains('phone-code')).toBe(true);
    expect((container.querySelector('.right-col') as HTMLElement).style.display).toBe('none');
  });

  it('switches to the terminal panel when the Terminal toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = renderView();
    await user.click(screen.getByRole('button', { name: 'Terminal' }));
    expect(container.querySelector('.left-col')!.classList.contains('phone-terminal')).toBe(true);
    expect((container.querySelector('.right-col') as HTMLElement).style.display).toBe('none');
  });
});

describe('BrokenCodeView — Ask mentor (modal)', () => {
  it('opens the mentor modal and injects the current editor buffer', async () => {
    const user = userEvent.setup();
    renderView();
    act(() => {
      capturedOnMessage({
        type: 'code_update',
        filename: 'solution.py',
        language: 'python',
        content: 'def sum_to(n):\n    return 0',
      } as ServerMessage);
    });
    mockSend.mockClear();

    await user.click(screen.getByText('Ask mentor'));
    expect(await screen.findByRole('dialog', { name: 'Mentor chat' })).toBeInTheDocument();

    const join = await waitFor(() => {
      const m = mockSend.mock.calls
        .map((c) => c[0] as Record<string, unknown>)
        .find((m) => m.type === 'join' && m.conv_id === 'mentor-test-id');
      expect(m).toBeDefined();
      return m!;
    });
    expect(join.is_popup).toBe(true);
    expect(join.parent_conv_id).toBe('broken-code-test-id');
    expect(join.parent_code).toBe('def sum_to(n):\n    return 0');
    expect(join.parent_code_language).toBe('python');
  });
});

describe('BrokenCodeView — Files panel', () => {
  it('shows the exercise sandbox files under the terminal', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/sandbox-files')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({
            status: 'ok',
            computed_at: '2026-07-26T00:00:00Z',
            files: [{ name: 'readings.csv', size_bytes: 120, is_dir: false, uploaded: true, note: '' }],
          }),
        } as Response);
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) } as Response);
    });
    renderView();
    expect(await screen.findByText('readings.csv')).toBeInTheDocument();
  });
});

describe('BrokenCodeView — chat attachments carry their own budgets', () => {
  function unlockEditor() {
    act(() => {
      capturedOnMessage(makeHistorySnapshot('broken-code-test-id', []));
      capturedOnMessage({ type: 'editor_unlocked', conv_id: 'broken-code-test-id' });
    });
  }

  it('sends the edited code as its own field, leaving the chat body as typed', async () => {
    const user = userEvent.setup();
    renderView();
    unlockEditor();
    act(() => {
      capturedOnMessage({
        type: 'code_update', filename: 'q.py', language: 'python', content: 'fixed = True',
      });
    });
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'is this the fix?{Enter}');

    const chat = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chat).toHaveLength(1);
    expect(chat[0][0].content).toBe('is this the fix?');
    expect(chat[0][0].code).toBe('fixed = True');
    expect(chat[0][0].code_language).toBe('python');
  });

  it('sends pending run output as its own field, clipped to its own budget', async () => {
    const user = userEvent.setup();
    renderView();
    unlockEditor();
    act(() => {
      capturedOnMessage({
        type: 'terminal_output',
        lines: [{ stream: 'stdout', text: 'HEAD' + 'x'.repeat(6000) + 'TAIL' }],
      });
    });
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'what does that mean?{Enter}');

    const chat = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chat[0][0].content).toBe('what does that mean?');
    const output: string = chat[0][0].terminal_output;
    expect(output.length).toBeLessThanOrEqual(2000);
    expect(output.startsWith('HEAD')).toBe(true);
    expect(output.endsWith('TAIL')).toBe(true);
  });

  it('refuses the turn and keeps the text when the code is over budget', async () => {
    const user = userEvent.setup();
    renderView();
    unlockEditor();
    act(() => {
      capturedOnMessage({
        type: 'code_update', filename: 'q.py', language: 'python', content: 'z'.repeat(3412),
      });
    });
    mockSend.mockClear();

    const input = screen.getByPlaceholderText(/message/i);
    await user.type(input, 'take a look{Enter}');

    expect(mockSend.mock.calls.filter((c) => c[0].type === 'chat_message')).toHaveLength(0);
    expect((input as HTMLTextAreaElement).value).toBe('take a look');
    expect(screen.getByText(/3,412 characters/)).toBeInTheDocument();
  });
});
