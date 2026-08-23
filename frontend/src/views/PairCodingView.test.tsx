import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import {
  makeHistorySnapshot,
  makeHistoryMessage,
  makeCodeUpdate,
  makeTerminalOutput,
} from '../test/fixtures';

let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockOnOpen = (h: () => void) => { h(); return () => {}; };
const { mockGetMentorForParent } = vi.hoisted(() => ({
  mockGetMentorForParent: vi.fn((_p: string) => 'mentor-test-id'),
}));

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: 'connected', send: mockSend, onOpen: mockOnOpen };
  },
}));

vi.mock('../lib/convId', () => ({
  getOrCreateConvId: () => 'pair-test-id',
  freshConvId: () => 'pair-test-id-fresh',
  exerciseWasUpdatedSinceLastSession: () => false,
  getOrCreateMentorConvIdForParent: (parentConvId: string) =>
    Promise.resolve(mockGetMentorForParent(parentConvId)),
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'testuser',
  getUserRole: () => 'user',
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

// Re-stub fetch after any vi.unstubAllGlobals() call in individual tests.
beforeEach(() => {
  vi.stubGlobal('fetch', mockFetch);
  mockGetMentorForParent.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.stubGlobal('fetch', mockFetch);
});

const MOCK_EXERCISE = {
  id: 1,
  kind: 'pair_coding',
  title: 'Test Pair Exercise',
  description: null,
  manager_prompt: null,
  topics: null,
  mode: 'driver',
  focus: 'medium',
  starter_code: null,
  allow_student_reset: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function makeExerciseResponse(exercise: typeof MOCK_EXERCISE | null = MOCK_EXERCISE) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve(exercise) });
}

function injectMessage(msg: ServerMessage) {
  act(() => capturedOnMessage(msg));
}

async function renderView(extraRouteState: Record<string, unknown> = {}) {
  vi.resetModules();
  const { PairCodingView } = await import('./PairCodingView');
  const result = render(
    <PairCodingView
      routeState={{
        convId: 'pair-test-id',
        exerciseId: 1,
        mode: 'driver',
        exercise: MOCK_EXERCISE,
        ...extraRouteState,
      }}
    />,
  );
  await waitFor(() => screen.getByRole('textbox', { name: /code/i }));
  return result;
}

describe('PairCodingView — join', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends a join message with the pair conv_id on open', async () => {
    await renderView();
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'pair-test-id' })
    );
  });
});

describe('PairCodingView — browser Back leaves in progress', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends end_session in_progress on popstate (no confirmation modal)', async () => {
    await renderView();
    mockSend.mockClear();
    act(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'pair-test-id',
        status: 'in_progress',
      })
    );
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('PairCodingView — Ask mentor (modal)', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    mockGetMentorForParent.mockClear();
    vi.resetModules();
  });

  it('opens the mentor modal keyed by the pair parent conv_id', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByText('Ask mentor'));

    expect(await screen.findByRole('dialog', { name: 'Mentor chat' })).toBeInTheDocument();
    expect(mockGetMentorForParent).toHaveBeenCalledWith('pair-test-id');
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({
          type: 'join',
          conv_id: 'mentor-test-id',
          is_popup: true,
          parent_conv_id: 'pair-test-id',
        })
      )
    );
  });

  it('injects the current editor buffer as live code on the join', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'x = 42', language: 'python' }));
    mockSend.mockClear();

    await user.click(screen.getByText('Ask mentor'));
    await screen.findByRole('dialog', { name: 'Mentor chat' });

    const join = await waitFor(() => {
      const m = mockSend.mock.calls
        .map((c) => c[0] as Record<string, unknown>)
        .find((m) => m.type === 'join' && m.conv_id === 'mentor-test-id');
      expect(m).toBeDefined();
      return m!;
    });
    expect(join.parent_code).toBe('x = 42');
    expect(join.parent_code_language).toBe('python');
  });
});

describe('PairCodingView — routeState', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderWithRouteState(routeState: {
    convId: string;
    exerciseId?: number;
    mode?: string;
    exercise?: { allow_student_reset?: boolean };
  }) {
    const { PairCodingView } = await import('./PairCodingView');
    const result = render(<PairCodingView routeState={routeState as never} />);
    // Navigator mode uses NavigatorCodePanel (no textarea); wait for the TopBar instead
    await waitFor(() => screen.getByRole('button', { name: /start again/i }));
    return result;
  }

  it('uses convId from routeState without fetching exercise', async () => {
    await renderWithRouteState({ convId: 'pair-route-id' });
    expect(mockFetch).not.toHaveBeenCalled();
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'pair-route-id' })
    );
  });

  it('includes exercise_id in join message when provided', async () => {
    await renderWithRouteState({ convId: 'pair-route-id', exerciseId: 7 });
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', exercise_id: 7 })
    );
  });

  it('includes mode in join message when provided', async () => {
    await renderWithRouteState({ convId: 'pair-route-id', exerciseId: 7, mode: 'navigator' });
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', mode: 'navigator' })
    );
  });
});

describe('PairCodingView — history_snapshot seeds code panel', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('code_update from server populates the editable textarea', async () => {
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'print("starter")' }));
    const editor = screen.getByRole('textbox', { name: /code/i });
    expect(editor.textContent).toBe('print("starter")');
  });
});

describe('PairCodingView — combined code + chat send', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends the code as its own field when code is present', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'I changed the variable{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    // The chat body is what the student typed and nothing else — the code has
    // its own budget and is composed in by the server.
    expect(chatCalls[0][0].content).toBe('I changed the variable');
    expect(chatCalls[0][0].code).toBe('x = 1');
    expect(chatCalls[0][0].code_language).toBe('python');
  });

  it('refuses the turn, keeps the text and says the size when code is over budget', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'z'.repeat(3412), language: 'python' }));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'does this look right?{Enter}');

    expect(mockSend.mock.calls.filter((c) => c[0].type === 'chat_message')).toHaveLength(0);
    // The text survives so it can be sent once the code is trimmed.
    expect((chatInput as HTMLTextAreaElement).value).toBe('does this look right?');
    expect(screen.getByText(/3,412 characters/)).toBeInTheDocument();
    expect(screen.getByText(/3,000/)).toBeInTheDocument();
  });

  it('sends no code field when no code is present', async () => {
    const user = userEvent.setup();
    await renderView();
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'Hello{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].code).toBeUndefined();
    expect(chatCalls[0][0].content).toBe('Hello');
  });
});

describe('PairCodingView — Leave Session', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('renders the Leave Session button', async () => {
    await renderView();
    expect(screen.getByRole('button', { name: /leave session/i })).toBeInTheDocument();
  });

  it('clicking I\'ll be back navigates to exercise-list for pair_coding', async () => {
    const user = userEvent.setup();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /still in progress/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'pair-test-id',
        status: 'in_progress',
      })
    );
    expect(events).toHaveLength(1);
    expect(events[0].detail.route).toBe('exercise-list');
    expect(events[0].detail.state).toEqual({ kind: 'pair_coding' });
  });
});

describe('PairCodingView — CODE CHANGE filtering', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sending a code change does not add a [CODE CHANGE] entry to displayed messages', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'I changed x{Enter}');

    const messages = screen.queryAllByText(/\[CODE CHANGE\]/);
    expect(messages).toHaveLength(0);
  });

  it('a normal chat message IS added to the displayed messages', async () => {
    const user = userEvent.setup();
    await renderView();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'Hello there{Enter}');

    expect(screen.getByText('Hello there')).toBeInTheDocument();
  });

  it('extracts user text from [CODE CHANGE] messages in history_snapshot', async () => {
    await renderView();
    injectMessage(
      makeHistorySnapshot('pair-test-id', [
        makeHistoryMessage({ role: 'user', content: '[CODE CHANGE]\nsome commentary\n\n```python\nx = 1\n```' }),
        makeHistoryMessage({ role: 'assistant', content: 'Looks good!' }),
      ]),
    );

    expect(screen.queryByText(/\[CODE CHANGE\]/)).toBeNull();
    expect(screen.getByText('some commentary')).toBeInTheDocument();
    expect(screen.getByText('Looks good!')).toBeInTheDocument();
  });

  it('does not filter non-CODE-CHANGE messages from history_snapshot', async () => {
    await renderView();
    injectMessage(
      makeHistorySnapshot('pair-test-id', [
        makeHistoryMessage({ role: 'user', content: 'What does this do?' }),
        makeHistoryMessage({ role: 'assistant', content: 'It prints a number.' }),
      ]),
    );

    expect(screen.getByText('What does this do?')).toBeInTheDocument();
    expect(screen.getByText('It prints a number.')).toBeInTheDocument();
  });
});

describe('PairCodingView — Run Code button', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends run_code message with current code when Run Code is clicked', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'print(42)', language: 'python' }));
    mockSend.mockClear();

    await user.click(screen.getByRole('button', { name: /run/i }));

    const runCalls = mockSend.mock.calls.filter((c) => c[0].type === 'run_code');
    expect(runCalls.length).toBe(1);
    expect(runCalls[0][0].code.content).toBe('print(42)');
    expect(runCalls[0][0].code.language).toBe('python');
  });

  it('will not fire a second run while the first is still going', async () => {
    // Shared with every other run view via useRunGate: a double-click used to
    // put two run frames inside the server's floor and come back as a throttle
    // notice worded as though a message had been sent to the coach.
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'print(42)', language: 'python' }));
    mockSend.mockClear();

    const run = screen.getByRole('button', { name: /run/i });
    await user.click(run);
    await user.click(run);
    expect(mockSend.mock.calls.filter((c) => c[0].type === 'run_code').length).toBe(1);

    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: '42' }]));
    await user.click(screen.getByRole('button', { name: /run/i }));
    expect(mockSend.mock.calls.filter((c) => c[0].type === 'run_code').length).toBe(2);
  });

  it('terminal_output from server is displayed', async () => {
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: '42' }]));
    expect(screen.getByText('42')).toBeInTheDocument();
  });

  it('shows Run button in driver mode', async () => {
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-drv-id', exerciseId: 1, mode: 'driver' }} />);
    await waitFor(() => screen.getByRole('textbox', { name: /code/i }));
    expect(screen.getByRole('button', { name: /^run$/i })).toBeInTheDocument();
  });

  it('shows Run button in navigator mode', async () => {
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-nav-id', exerciseId: 1, mode: 'navigator' }} />);
    await waitFor(() => screen.getByRole('button', { name: /start again/i }));
    expect(screen.getByRole('button', { name: /^run$/i })).toBeInTheDocument();
  });

  it('navigator Run sends run_code with the AI-written snapshot', async () => {
    const user = userEvent.setup();
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-nav-id', exerciseId: 1, mode: 'navigator' }} />);
    await waitFor(() => screen.getByRole('button', { name: /start again/i }));
    injectMessage(makeCodeUpdate({ content: "print('nav')", language: 'python' }));
    mockSend.mockClear();

    await user.click(screen.getByRole('button', { name: /^run$/i }));

    const runCalls = mockSend.mock.calls.filter((c) => c[0].type === 'run_code');
    expect(runCalls.length).toBe(1);
    expect(runCalls[0][0].code.content).toBe("print('nav')");
    expect(runCalls[0][0].code.language).toBe('python');
  });
});

describe('PairCodingView — Start Again', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('renders a Start Again button', async () => {
    await renderView();
    expect(screen.getByRole('button', { name: /start again/i })).toBeInTheDocument();
  });

  it('does nothing when confirm is cancelled', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => false);
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    expect(mockSend).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it('sends archive_session with current conv_id on confirm', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'archive_session', conv_id: 'pair-test-id' })
      )
    );
    vi.unstubAllGlobals();
  });

  it('sends join with new conv_id after confirming Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'pair-test-id-fresh' })
      )
    );
    vi.unstubAllGlobals();
  });

  it('includes exercise_id and mode in every fresh join after Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView({ exerciseId: 7, mode: 'driver' });
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    // Both the explicit handler join and the effect-driven join target the fresh
    // conv_id; assert every one carries the exercise context so neither path can
    // leave the persona ungrounded (the bug: the explicit join omitted these).
    await waitFor(() =>
      expect(
        mockSend.mock.calls
          .map((c) => c[0])
          .filter((m) => m.type === 'join' && m.conv_id === 'pair-test-id-fresh').length
      ).toBeGreaterThan(0)
    );
    const freshJoins = mockSend.mock.calls
      .map((c) => c[0])
      .filter((m) => m.type === 'join' && m.conv_id === 'pair-test-id-fresh');
    freshJoins.forEach((j) => {
      expect(j.exercise_id).toBe(7);
      expect(j.mode).toBe('driver');
    });
    vi.unstubAllGlobals();
  });

  it('clears chat messages after confirming Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView();
    injectMessage({ type: 'chat_message', conv_id: 'pair-test-id', sender: 'Pair Coder', content: 'Hello student' });
    expect(screen.getByText('Hello student')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    await waitFor(() =>
      expect(screen.queryByText('Hello student')).toBeNull()
    );
    vi.unstubAllGlobals();
  });

  it('clears code panel after confirming Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'print("hello")' }));
    expect(screen.getByRole('textbox', { name: /code/i }).textContent).toBe('print("hello")');
    await user.click(screen.getByRole('button', { name: /start again/i }));
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: /code/i }).textContent).toBe('')
    );
    vi.unstubAllGlobals();
  });

  it('clears terminal after confirming Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'terminal output line' }]));
    expect(screen.getByText('terminal output line')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /start again/i }));
    await waitFor(() =>
      expect(screen.queryByText('terminal output line')).toBeNull()
    );
    vi.unstubAllGlobals();
  });
});

describe('PairCodingView — description modal', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderWithDescription(description: string | null) {
    const { PairCodingView } = await import('./PairCodingView');
    const result = render(
      <PairCodingView routeState={{ convId: 'pair-route-id', exercise: { description } } as never} />
    );
    await waitFor(() => screen.getByRole('textbox', { name: /code/i }));
    return result;
  }

  it('does not show About button when exercise has no description', async () => {
    await renderWithDescription(null);
    expect(screen.queryByRole('button', { name: /about/i })).toBeNull();
  });

  it('shows About button when exercise has a description', async () => {
    await renderWithDescription('Implement a stack in Python.');
    expect(screen.getByRole('button', { name: /about/i })).toBeInTheDocument();
  });

  it('clicking About opens a dialog with the exercise description', async () => {
    const user = userEvent.setup();
    await renderWithDescription('Implement a stack in Python.');
    await user.click(screen.getByRole('button', { name: /about/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Implement a stack in Python.')).toBeInTheDocument();
  });

  it('clicking × closes the description modal', async () => {
    const user = userEvent.setup();
    await renderWithDescription('Implement a stack in Python.');
    await user.click(screen.getByRole('button', { name: /about/i }));
    await user.click(screen.getByRole('button', { name: /close/i }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe("PairCodingView — I'm finished button", () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it("I'm finished button sends end_session message", async () => {
    const user = userEvent.setup();
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /I'm finished/i }));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'pair-test-id',
        status: 'finished',
      })
    );
  });

  it("I'm finished button navigates to exercise-list for pair_coding", async () => {
    const user = userEvent.setup();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    await renderView();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /I'm finished/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(events).toHaveLength(1);
    expect(events[0].detail.route).toBe('exercise-list');
    expect(events[0].detail.state).toEqual({ kind: 'pair_coding' });
  });
});

describe('PairCodingView — navigator mode', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderInNavigatorMode() {
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-nav-id', exerciseId: 1, mode: 'navigator' }} />);
    // Navigator mode uses NavigatorCodePanel (no textarea); wait for the TopBar to appear
    await waitFor(() => screen.getByRole('button', { name: /start again/i }));
  }

  it('navigator mode does not render an editable code textarea', async () => {
    await renderInNavigatorMode();
    expect(screen.queryByRole('textbox', { name: /code/i })).toBeNull();
  });

  it('does not include code block in message sent in navigator mode', async () => {
    const user = userEvent.setup();
    await renderInNavigatorMode();
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'looks good{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].content).not.toContain('[CODE CHANGE]');
    expect(chatCalls[0][0].content).toBe('looks good');
  });
});

describe('PairCodingView — no active exercise', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('shows no-exercise state when API returns null', async () => {
    vi.resetModules();
    mockFetch.mockReturnValueOnce(makeExerciseResponse(null));
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView />);
    await waitFor(() =>
      expect(screen.getByText(/no active exercise/i)).toBeInTheDocument()
    );
  });
});

describe('PairCodingView — exercise_reset modal', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    mockSend.mockClear();
    vi.resetModules();
  });

  it('shows reset modal when exercise_reset WS message is received', async () => {
    await renderView();
    injectMessage({ type: 'exercise_reset', message: 'Exercise updated by manager.' });
    await waitFor(() =>
      expect(screen.getByRole('dialog')).toBeInTheDocument()
    );
  });

  it('reset modal offers Start fresh and a way to read what changed', async () => {
    await renderView();
    injectMessage({ type: 'exercise_reset', message: 'Exercise updated.' });
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /start fresh/i })).toBeInTheDocument()
    );
    expect(screen.getByRole('button', { name: /read what changed/i })).toBeInTheDocument();
  });

  it('frames the reset as replaced rather than deleted', async () => {
    // The transcript is still on screen behind the modal and still in the
    // student's history; calling it "archived" reads as a deletion.
    await renderView();
    injectMessage({ type: 'exercise_reset', message: 'Exercise updated.' });
    await waitFor(() => screen.getByRole('dialog'));
    expect(screen.getByRole('dialog')).toHaveTextContent(/still saved/i);
  });
});

describe('PairCodingView — exercise_updated notice', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    mockSend.mockClear();
    vi.resetModules();
  });

  it('shows a notice, not a modal, when the session is kept', async () => {
    await renderView();
    injectMessage({ type: 'exercise_updated', severity: 'cosmetic' });
    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(/updated this exercise/i)
    );
    // Crucially not an eviction: the student is not stopped from carrying on.
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('says the conversation is unaffected', async () => {
    await renderView();
    injectMessage({ type: 'exercise_updated', severity: 'divergent' });
    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(/conversation is unaffected/i)
    );
  });

  it('lets the student dismiss it, since nothing here needs acting on', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage({ type: 'exercise_updated', severity: 'cosmetic' });
    await waitFor(() => screen.getByRole('status'));

    await user.click(screen.getByLabelText('Dismiss this notice'));
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('offers a restart the student may decline', async () => {
    await renderView();
    injectMessage({ type: 'exercise_updated', severity: 'breaking' });
    await waitFor(() => screen.getByRole('status'));
    expect(screen.getByRole('button', { name: /start over/i })).toBeInTheDocument();
  });

  it('offers What changed', async () => {
    await renderView();
    injectMessage({ type: 'exercise_updated', severity: 'cosmetic' });
    await waitFor(() => screen.getByRole('status'));
    expect(screen.getByRole('button', { name: /what changed/i })).toBeInTheDocument();
  });
});

describe('PairCodingView — allow_student_reset', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    mockSend.mockClear();
    vi.resetModules();
  });

  async function renderWithReset(allow_student_reset: boolean) {
    const exercise = { ...MOCK_EXERCISE, allow_student_reset };
    const { PairCodingView } = await import('./PairCodingView');
    render(
      <PairCodingView
        routeState={{
          convId: 'pair-test-id',
          exerciseId: exercise.id,
          mode: 'driver',
          exercise,
        }}
      />,
    );
    await waitFor(() => screen.getByRole('textbox', { name: /code/i }));
  }

  it('Start Again button is enabled when allow_student_reset is true', async () => {
    await renderWithReset(true);
    const btn = screen.getByRole('button', { name: /start again/i });
    expect(btn).not.toBeDisabled();
  });

  it('Start Again button is disabled when allow_student_reset is false', async () => {
    await renderWithReset(false);
    const btn = screen.getByRole('button', { name: /start again/i });
    expect(btn).toBeDisabled();
  });

  it('disabled Start Again button has the manager tooltip as title', async () => {
    await renderWithReset(false);
    const btn = screen.getByRole('button', { name: /start again/i });
    expect(btn).toHaveAttribute(
      'title',
      'This option has been turned off for this exercise by the exercise manager.'
    );
  });

  it('enabled Start Again button has no title attribute', async () => {
    await renderWithReset(true);
    const btn = screen.getByRole('button', { name: /start again/i });
    expect(btn).not.toHaveAttribute('title');
  });
});

describe('PairCodingView — message click to revert code state', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderInNavigatorMode() {
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-nav-id', exerciseId: 1, mode: 'navigator' }} />);
    await waitFor(() => screen.getByRole('button', { name: /start again/i }));
  }

  it('clicking a peer message jumps to the associated code state', async () => {
    const user = userEvent.setup();
    await renderInNavigatorMode();

    injectMessage(makeCodeUpdate({ content: 'x = 1' }));
    injectMessage({ type: 'chat_message', conv_id: 'pair-nav-id', sender: 'Pair Coder', content: 'First version', timestamp: '2024-01-01T00:00:01.000Z' });
    injectMessage(makeCodeUpdate({ content: 'x = 2' }));
    injectMessage({ type: 'chat_message', conv_id: 'pair-nav-id', sender: 'Pair Coder', content: 'Second version', timestamp: '2024-01-01T00:00:02.000Z' });

    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());

    // Click the first peer message to jump back
    await user.click(screen.getByText(/First version/i));
    await waitFor(() => expect(screen.getByText('Step 1 of 2')).toBeInTheDocument());
  });

  it('new code update clears the message selection (jumps to Current)', async () => {
    const user = userEvent.setup();
    await renderInNavigatorMode();

    injectMessage(makeCodeUpdate({ content: 'x = 1' }));
    injectMessage({ type: 'chat_message', conv_id: 'pair-nav-id', sender: 'Pair Coder', content: 'First version', timestamp: '2024-01-01T00:00:01.000Z' });
    injectMessage(makeCodeUpdate({ content: 'x = 2' }));
    injectMessage({ type: 'chat_message', conv_id: 'pair-nav-id', sender: 'Pair Coder', content: 'Second version', timestamp: '2024-01-01T00:00:02.000Z' });

    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());
    await user.click(screen.getByText(/First version/i));
    await waitFor(() => expect(screen.getByText('Step 1 of 2')).toBeInTheDocument());

    injectMessage(makeCodeUpdate({ content: 'x = 3' }));
    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());
  });

  it('clicking a message jumps the code state in driver mode too', async () => {
    const user = userEvent.setup();
    await renderView(); // driver mode (default)

    injectMessage({
      type: 'history_snapshot',
      conv_id: 'pair-test-id',
      messages: [
        makeHistoryMessage({ role: 'assistant', content: 'First version', ts: '2024-01-01T00:00:01.000Z' }),
        makeHistoryMessage({ role: 'assistant', content: 'Second version', ts: '2024-01-01T00:00:02.000Z' }),
      ],
      code_history: [
        { language: 'python', content: 'x = 1', ts: '2024-01-01T00:00:01.000Z' },
        { language: 'python', content: 'x = 2', ts: '2024-01-01T00:00:02.000Z' },
      ],
    } as ServerMessage);

    await waitFor(() => expect(screen.getByText('2 / 2')).toBeInTheDocument());
    await user.click(screen.getByText(/First version/i));
    await waitFor(() => expect(screen.getByText('1 / 2')).toBeInTheDocument());
  });

  it('code_history in history_snapshot enables message click navigation', async () => {
    const user = userEvent.setup();
    await renderInNavigatorMode();

    injectMessage({
      type: 'history_snapshot',
      conv_id: 'pair-nav-id',
      messages: [
        makeHistoryMessage({ role: 'assistant', content: 'First version', ts: '2024-01-01T00:00:01.000Z' }),
        makeHistoryMessage({ role: 'assistant', content: 'Second version', ts: '2024-01-01T00:00:02.000Z' }),
      ],
      code_history: [
        { language: 'python', content: 'x = 1', ts: '2024-01-01T00:00:01.000Z' },
        { language: 'python', content: 'x = 2', ts: '2024-01-01T00:00:02.000Z' },
      ],
    } as ServerMessage);

    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());
    await user.click(screen.getByText(/First version/i));
    await waitFor(() => expect(screen.getByText('Step 1 of 2')).toBeInTheDocument());
  });
});

describe('PairCodingView — skip unchanged code', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends code with message when code changed since last send', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'first message{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].code).toBe('x = 1');
  });

  it('omits code when code unchanged since last send', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'first message{Enter}');
    mockSend.mockClear();

    // Second send without changing the code
    await user.type(chatInput, 'second message{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].code).toBeUndefined();
    expect(chatCalls[0][0].content).toBe('second message');
  });

  it('resends code after session reset', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    await renderView();
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'first message{Enter}');
    mockSend.mockClear();

    await user.click(screen.getByRole('button', { name: /start again/i }));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'pair-test-id-fresh' })
      )
    );
    mockSend.mockClear();

    // Set code to the same value again (reset cleared the code panel)
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));

    await user.type(chatInput, 'second message{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].code).toBe('x = 1');
    vi.unstubAllGlobals();
  });
});

describe('PairCodingView — driver code history', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('adds snapshot to driver history on send with changed code', async () => {
    const user = userEvent.setup();
    await renderView(); // default MOCK_EXERCISE has mode: 'driver'

    // Code update from server sets codeValue (also pushes 1 snapshot via code_update handler)
    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));

    // Send message — handleSend pushes another snapshot (x=1 !== lastSentCodeRef='')
    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'first message{Enter}');

    // historyLength is now 2 → nav bar with Back button should appear
    await waitFor(() => expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument());
  });

  it('does not add snapshot when code unchanged', async () => {
    const user = userEvent.setup();
    await renderView();

    injectMessage(makeCodeUpdate({ content: 'x = 1', language: 'python' }));

    const chatInput = screen.getByPlaceholderText(/message/i);
    // First send — code changed (x=1 !== '')
    await user.type(chatInput, 'first message{Enter}');
    await waitFor(() => expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument());

    // Second send — code unchanged (lastSentCodeRef is now 'x=1', codeValue still 'x=1')
    await user.type(chatInput, 'second message{Enter}');

    // historyLength should stay at 2, label shows "2 / 2"
    await waitFor(() => expect(screen.getByText('2 / 2')).toBeInTheDocument());
  });

  it('seeds driver history from history_snapshot code_history', async () => {
    await renderView();

    injectMessage(makeHistorySnapshot('pair-test-id', [], [
      { language: 'python', content: 'x = 1', ts: '2024-01-01T00:00:01.000Z' },
      { language: 'python', content: 'x = 2', ts: '2024-01-01T00:00:02.000Z' },
    ]));

    // 2 snapshots seeded → nav bar appears
    await waitFor(() => expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument());
  });
});

describe('PairCodingView — navigator code history', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderInNavigatorMode() {
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-nav-id', exerciseId: 1, mode: 'navigator' }} />);
    await waitFor(() => screen.getByRole('button', { name: /start again/i }));
  }

  it('navigation arrows appear after two code updates arrive', async () => {
    await renderInNavigatorMode();
    injectMessage(makeCodeUpdate({ content: 'x = 1' }));
    injectMessage(makeCodeUpdate({ content: 'x = 2' }));
    await waitFor(() => expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /forward/i })).toBeInTheDocument();
  });

  it('no navigation arrows after only one code update', async () => {
    await renderInNavigatorMode();
    injectMessage(makeCodeUpdate({ content: 'x = 1' }));
    await waitFor(() => screen.getByText('Current'));
    expect(screen.queryByRole('button', { name: /back/i })).toBeNull();
  });

  it('history_snapshot with code_history seeds navigation controls', async () => {
    await renderInNavigatorMode();
    injectMessage({
      type: 'history_snapshot',
      conv_id: 'pair-nav-id',
      messages: [],
      code_history: [
        { language: 'python', content: 'x = 1', ts: '2024-01-01T00:00:00.000Z' },
        { language: 'python', content: 'x = 2', ts: '2024-01-01T00:01:00.000Z' },
      ],
    } as ServerMessage);
    await waitFor(() => expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument());
  });

  it('new code_update while viewing history auto-advances to Current', async () => {
    const user = userEvent.setup();
    await renderInNavigatorMode();
    injectMessage(makeCodeUpdate({ content: 'x = 1' }));
    injectMessage(makeCodeUpdate({ content: 'x = 2' }));
    await waitFor(() => screen.getByRole('button', { name: /back/i }));

    // Navigate back to step 1
    await user.click(screen.getByRole('button', { name: /back/i }));
    await waitFor(() => expect(screen.getByText('Step 1 of 2')).toBeInTheDocument());

    // New code arrives → should snap to Current
    injectMessage(makeCodeUpdate({ content: 'x = 3' }));
    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());
  });

  it('driver mode still renders an editable textarea', async () => {
    const { PairCodingView } = await import('./PairCodingView');
    render(<PairCodingView routeState={{ convId: 'pair-drv-id', exerciseId: 1, mode: 'driver' }} />);
    await waitFor(() => screen.getByRole('textbox', { name: /code/i }));
    expect(screen.getByRole('textbox', { name: /code/i })).toBeInTheDocument();
  });
});

describe('PairCodingView — terminal output prepend', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('prepends pending terminal output to next student message content sent to server', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'hello output' }]));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'why did this print?{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].terminal_output).toContain('hello output');
    expect(chatCalls[0][0].content).toBe('why did this print?');
  });

  it('shows only user text in chat history (not terminal output tag)', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'hello output' }]));

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'why did this print?{Enter}');

    // User text appears in chat; the [TERMINAL OUTPUT] marker never surfaces as a chat bubble
    expect(screen.getByText('why did this print?')).toBeInTheDocument();
    expect(screen.queryByText(/\[TERMINAL OUTPUT\]/)).toBeNull();
  });

  it('does not prepend output if buffer is empty', async () => {
    const user = userEvent.setup();
    await renderView();
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'just a question{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].terminal_output).toBeUndefined();
    expect(chatCalls[0][0].content).toBe('just a question');
  });

  it('clears buffer after send so second message has no terminal output', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'output line' }]));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'first question{Enter}');
    mockSend.mockClear();

    await user.type(chatInput, 'second question{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chatCalls.length).toBe(1);
    expect(chatCalls[0][0].terminal_output).toBeUndefined();
    expect(chatCalls[0][0].content).toBe('second question');
  });

  it('clips terminal output to its own budget, keeping both ends', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'HEAD' + 'x'.repeat(6000) + 'TAIL' }]));
    mockSend.mockClear();

    const chatInput = screen.getByPlaceholderText(/message/i);
    await user.type(chatInput, 'truncate test{Enter}');

    const chatCalls = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    const output: string = chatCalls[0][0].terminal_output;
    expect(output.length).toBeLessThanOrEqual(2000);
    expect(output.startsWith('HEAD')).toBe(true);
    expect(output.endsWith('TAIL')).toBe(true);
    expect(output).toContain('characters omitted');
  });

  it('tells the student in chat when a run was too long to share whole', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'x'.repeat(6000) }]));
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'what happened?{Enter}');

    expect(screen.getByText(/left out of what was shared/i)).toBeInTheDocument();
  });

  it('says nothing when the whole run fitted', async () => {
    const user = userEvent.setup();
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'short output' }]));
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'what happened?{Enter}');

    expect(screen.queryByText(/left out of what was shared/i)).not.toBeInTheDocument();
  });
});

describe('PairCodingView — phone layout', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
    // jsdom has no matchMedia; install a phone-matching stub so useIsPhone is true.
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

  it('renders a Chat|Code|Terminal toggle and shows the chat panel by default', async () => {
    const { container } = await renderView();
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Code' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Terminal' })).toBeInTheDocument();
    // Chat active by default: left-col hidden, chat-panel visible.
    expect(container.querySelector('.left-col')!.classList.contains('hidden')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(false);
  });

  it('switches to the code panel when the Code toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = await renderView();
    await user.click(screen.getByRole('button', { name: 'Code' }));
    const leftCol = container.querySelector('.left-col')!;
    expect(leftCol.classList.contains('hidden')).toBe(false);
    expect(leftCol.classList.contains('phone-code')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(true);
  });

  it('switches to the terminal panel when the Terminal toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = await renderView();
    await user.click(screen.getByRole('button', { name: 'Terminal' }));
    expect(container.querySelector('.left-col')!.classList.contains('phone-terminal')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(true);
  });
});

describe('PairCodingView — streamed replies (chat_chunk / chat_done)', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
  });

  it('accumulates chunks into one growing Pair Coder bubble and finalizes on chat_done', async () => {
    await renderView();
    injectMessage({ type: 'chat_chunk', conv_id: 'pair-test-id', sender: 'Pair Coder', delta: 'Nice ' });
    injectMessage({ type: 'chat_chunk', conv_id: 'pair-test-id', sender: 'Pair Coder', delta: 'approach!' });
    expect(screen.getByText('Nice approach!')).toBeInTheDocument();
    expect(screen.getAllByText('Pair Coder')).toHaveLength(1);

    injectMessage({ type: 'chat_done', conv_id: 'pair-test-id', ts: '2026-06-12T00:00:01Z' });
    injectMessage({ type: 'chat_chunk', conv_id: 'pair-test-id', sender: 'Pair Coder', delta: 'Next turn' });
    expect(screen.getAllByText('Pair Coder')).toHaveLength(2);
  });
});

describe('PairCodingView — Files panel layout', () => {
  it('gives the Files panel its own resize border, separate from the terminal', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/sandbox-files')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.resolve({
            status: 'ok',
            computed_at: '2026-07-26T00:00:00Z',
            files: [{ name: 'orders.csv', size_bytes: 12, is_dir: false, uploaded: true, note: '' }],
          }),
        } as Response);
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) } as Response);
    });
    const { container } = await renderView();
    await screen.findByText('orders.csv');

    // Two up/down handles in the left column (code|terminal and terminal|files),
    // and one left/right handle for the whole column against the chat.
    const leftCol = container.querySelector('.left-col')!;
    expect(leftCol.querySelectorAll('.resize-handle--vertical')).toHaveLength(2);
    expect(container.querySelectorAll('.resize-handle--horizontal')).toHaveLength(1);

    // The second one sits between the terminal and the Files panel.
    const handles = Array.from(leftCol.querySelectorAll('.resize-handle--vertical'));
    const filesPanel = leftCol.querySelector('.data-file-list')!;
    expect(handles[1].nextElementSibling).toBe(filesPanel);
    expect(
      handles[1].previousElementSibling?.classList.contains('terminal-panel'),
    ).toBe(true);
  });
});
