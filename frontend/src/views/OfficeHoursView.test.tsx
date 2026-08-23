import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import {
  makeHistorySnapshot,
  makeHistoryMessage,
  makeServerChatMessage,
  makeCodeUpdate,
  makeTerminalOutput,
  makeTerminalClear,
  makeCodeClear,
  makeSystemMessage,
} from '../test/fixtures';

// Capture the onMessage callback so tests can inject server messages directly.
let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockStatus: 'connecting' | 'connected' | 'disconnected' = 'connected';

// Stable reference — mimics useCallback([], []) in the real hook so that
// useJoinOnOpen's effect does not re-fire on every re-render.
const mockOnOpen = (h: () => void) => { h(); return () => {}; };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: mockStatus, send: mockSend, onOpen: mockOnOpen };
  },
}));

// Mock convId module with new API — use vi.fn() for exerciseWasUpdatedSinceLastSession
// so individual tests can override its return value without vi.doMock side effects.
const { mockWasUpdated, mockGetMentorForParent } = vi.hoisted(() => ({
  mockWasUpdated: vi.fn((_a: unknown, _b: unknown) => false),
  mockGetMentorForParent: vi.fn((_p: string) => 'mentor-test-id'),
}));

vi.mock('../lib/convId', () => ({
  getOrCreateConvId: () => 'office_hours-test-id',
  freshConvId: () => 'office_hours-test-id-fresh',
  exerciseWasUpdatedSinceLastSession: (a: unknown, b: unknown) => mockWasUpdated(a, b),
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

// Re-stub fetch after any vi.unstubAllGlobals() call in individual test suites.
beforeEach(() => {
  vi.stubGlobal('fetch', mockFetch);
});

const MOCK_EXERCISE = {
  id: 1,
  kind: 'ta_office_hours',
  title: 'Test Exercise',
  description: null,
  manager_prompt: null,
  topics: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function makeExerciseResponse(exercise: typeof MOCK_EXERCISE | null = MOCK_EXERCISE) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve(exercise) });
}

async function renderOfficeHoursView(extraRouteState: Record<string, unknown> = {}) {
  vi.resetModules();
  const { OfficeHoursView } = await import('./OfficeHoursView');
  const routeState = {
    convId: 'office_hours-test-id',
    exerciseId: 1,
    exercise: MOCK_EXERCISE,
    ...extraRouteState,
  };
  // Allow callers to remove the auto-added exercise via `{ exercise: undefined }`
  if (extraRouteState.exercise === undefined && 'exercise' in extraRouteState) {
    delete (routeState as Record<string, unknown>).exercise;
  }
  const result = render(<OfficeHoursView routeState={routeState as never} />);
  await waitFor(() => screen.getByRole('textbox'));
  return result;
}

function injectMessage(msg: ServerMessage) {
  act(() => capturedOnMessage(msg));
}

describe('OfficeHoursView — protocol dispatch', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    mockGetMentorForParent.mockClear();
    vi.resetModules();
  });

  it('history_snapshot with matching conv_id seeds the chat history', async () => {
    await renderOfficeHoursView();
    injectMessage(
      makeHistorySnapshot('office_hours-test-id', [
        makeHistoryMessage({ role: 'assistant', content: 'Seeded message' }),
      ])
    );
    expect(screen.getByText('Seeded message')).toBeInTheDocument();
  });

  it('history_snapshot with non-matching conv_id is ignored', async () => {
    await renderOfficeHoursView();
    injectMessage(
      makeHistorySnapshot('other-conv', [
        makeHistoryMessage({ role: 'assistant', content: 'Should not appear' }),
      ])
    );
    expect(screen.queryByText('Should not appear')).toBeNull();
  });

  it('chat_message with matching conv_id appends a peer bubble', async () => {
    await renderOfficeHoursView();
    injectMessage(makeServerChatMessage({ conv_id: 'office_hours-test-id', content: 'Hi from peer' }));
    expect(screen.getByText('Hi from peer')).toBeInTheDocument();
  });

  it('chat_message with non-matching conv_id is ignored', async () => {
    await renderOfficeHoursView();
    injectMessage(makeServerChatMessage({ conv_id: 'other-conv', content: 'Ignored message' }));
    expect(screen.queryByText('Ignored message')).toBeNull();
  });

  it('terminal_output appends lines to the terminal panel', async () => {
    await renderOfficeHoursView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'Hello stdout' }]));
    expect(screen.getByText('Hello stdout')).toBeInTheDocument();
  });

  it('terminal_clear removes all terminal lines', async () => {
    await renderOfficeHoursView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'output line' }]));
    injectMessage(makeTerminalClear());
    expect(screen.queryByText('output line')).toBeNull();
  });

  it('code_clear resets the code panel to empty (default filename)', async () => {
    await renderOfficeHoursView();
    injectMessage(makeCodeUpdate({ filename: 'edited.py' }));
    injectMessage(makeCodeClear());
    expect(screen.queryByText('edited.py')).toBeNull();
  });

  it('system message is appended as a system entry in chat', async () => {
    await renderOfficeHoursView();
    injectMessage(makeSystemMessage('Connection established'));
    expect(screen.getByText('Connection established')).toBeInTheDocument();
  });

  it('join is not re-sent when a chat_message arrives and causes a re-render', async () => {
    await renderOfficeHoursView();
    const joinsAfterMount = mockSend.mock.calls.filter((c) => c[0].type === 'join').length;
    injectMessage(makeServerChatMessage({ conv_id: 'office_hours-test-id', content: 'Hi' }));
    const joinsAfterMessage = mockSend.mock.calls.filter((c) => c[0].type === 'join').length;
    expect(joinsAfterMessage).toBe(joinsAfterMount);
  });
});

describe('OfficeHoursView — join on open', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends a join message when WebSocket opens', async () => {
    await renderOfficeHoursView();
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'office_hours-test-id', is_popup: false })
    );
  });
});

describe('OfficeHoursView — routeState', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderWithRouteState(routeState: {
    convId: string;
    exerciseId?: number;
    topicUid?: string;
    exercise?: { allow_student_reset?: boolean };
  }) {
    const { OfficeHoursView } = await import('./OfficeHoursView');
    const result = render(<OfficeHoursView routeState={routeState as never} />);
    await waitFor(() => screen.getByRole('textbox'));
    return result;
  }

  it('uses convId from routeState without fetching exercise', async () => {
    await renderWithRouteState({ convId: 'office_hours-route-id' });
    expect(mockFetch).not.toHaveBeenCalled();
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'office_hours-route-id' })
    );
  });

  it('includes exercise_id in join message when provided', async () => {
    await renderWithRouteState({ convId: 'office_hours-route-id', exerciseId: 42 });
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', exercise_id: 42 })
    );
  });

  it('includes topic_uid in join message when provided', async () => {
    await renderWithRouteState({ convId: 'office_hours-route-id', exerciseId: 42, topicUid: 'tuples' });
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', topic_uid: 'tuples' })
    );
  });

  it('disables Start Again when routeState.exercise.allow_student_reset is false', async () => {
    await renderWithRouteState({
      convId: 'office_hours-route-id',
      exercise: { allow_student_reset: false },
    });
    expect(screen.getByRole('button', { name: /start again/i })).toBeDisabled();
  });
});

describe('OfficeHoursView — handleSend', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('appends user entry to chat when a message is sent', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.type(screen.getByRole('textbox'), 'Hello there{Enter}');
    expect(screen.getByText('Hello there')).toBeInTheDocument();
  });

  it('sends chat_message over WebSocket when a message is sent', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    mockSend.mockClear(); // clear the join message
    await user.type(screen.getByRole('textbox'), 'test msg{Enter}');
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'chat_message', conv_id: 'office_hours-test-id', content: 'test msg' })
    );
  });
});

describe('OfficeHoursView — daily-limit retry', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('shows a retry button after a daily-cap notice and resends the same text once', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.type(screen.getByRole('textbox'), 'why is i undefined{Enter}');
    expect(screen.getByText('why is i undefined')).toBeInTheDocument();

    // Server rejects: over daily cap. Retry bar appears.
    injectMessage({ type: 'rate_limited', reason: 'spend_limit', retry_after_seconds: null } as ServerMessage);
    const retry = await screen.findByRole('button', { name: /retry last message/i });

    mockSend.mockClear();
    await user.click(retry);
    // Resent verbatim, exactly once, with no duplicate user bubble.
    expect(mockSend).toHaveBeenCalledTimes(1);
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'chat_message', content: 'why is i undefined' })
    );
    expect(screen.getAllByText('why is i undefined')).toHaveLength(1);
  });

  it('hides the retry button once a reply arrives', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.type(screen.getByRole('textbox'), 'hello{Enter}');
    injectMessage({ type: 'rate_limited', reason: 'spend_limit', retry_after_seconds: null } as ServerMessage);
    expect(await screen.findByRole('button', { name: /retry last message/i })).toBeInTheDocument();

    injectMessage(makeServerChatMessage({ conv_id: 'office_hours-test-id', content: 'Here is a hint.' }));
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: /retry last message/i })).not.toBeInTheDocument()
    );
  });

  it('does not show a retry button for a too_fast notice', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.type(screen.getByRole('textbox'), 'hello{Enter}');
    injectMessage({ type: 'rate_limited', reason: 'too_fast', retry_after_seconds: 2 } as ServerMessage);
    expect(screen.queryByRole('button', { name: /retry last message/i })).not.toBeInTheDocument();
  });

  it('shows a retry button after a retryable connection-issue notice and resends once', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.type(screen.getByRole('textbox'), 'why is i undefined{Enter}');
    expect(screen.getByText('why is i undefined')).toBeInTheDocument();

    // The LLM call hit a transient connection issue; the backend rolls the turn
    // back and sends a retryable system notice. Retry bar appears.
    injectMessage({ type: 'system', content: 'Connection issue.', retryable: true } as ServerMessage);
    const retry = await screen.findByRole('button', { name: /retry last message/i });

    mockSend.mockClear();
    await user.click(retry);
    expect(mockSend).toHaveBeenCalledTimes(1);
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'chat_message', content: 'why is i undefined' })
    );
    // No duplicate user bubble was appended on retry.
    expect(screen.getAllByText('why is i undefined')).toHaveLength(1);
  });

  it('does not show a retry button for a non-retryable system notice', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.type(screen.getByRole('textbox'), 'hello{Enter}');
    injectMessage({ type: 'system', content: 'History cleared.' } as ServerMessage);
    expect(screen.queryByRole('button', { name: /retry last message/i })).not.toBeInTheDocument();
  });
});

describe('OfficeHoursView — handleClearChat', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends archive_session with current conv_id when confirmed', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    await renderOfficeHoursView();
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    injectMessage(makeServerChatMessage({ conv_id: 'office_hours-test-id', content: 'some message' }));
    mockSend.mockClear();
    await user.click(screen.getByText('Start Again'));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'archive_session', conv_id: 'office_hours-test-id' })
      )
    );
    vi.unstubAllGlobals();
  });

  it('sends join with new conv_id after clearing', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    await renderOfficeHoursView();
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    mockSend.mockClear();
    await user.click(screen.getByText('Start Again'));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'office_hours-test-id-fresh' })
      )
    );
    vi.unstubAllGlobals();
  });

  it('includes exercise_id and topic_uid in every fresh join after Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    await renderOfficeHoursView({ exerciseId: 42, topicUid: 'dicts' });
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    mockSend.mockClear();
    await user.click(screen.getByText('Start Again'));
    // Both the explicit handler join and the effect-driven join target the fresh
    // conv_id; assert every one carries the exercise context so neither path can
    // leave the persona ungrounded (the bug: the explicit join omitted these).
    await waitFor(() =>
      expect(
        mockSend.mock.calls
          .map((c) => c[0])
          .filter((m) => m.type === 'join' && m.conv_id === 'office_hours-test-id-fresh').length
      ).toBeGreaterThan(0)
    );
    const freshJoins = mockSend.mock.calls
      .map((c) => c[0])
      .filter((m) => m.type === 'join' && m.conv_id === 'office_hours-test-id-fresh');
    freshJoins.forEach((j) => {
      expect(j.exercise_id).toBe(42);
      expect(j.topic_uid).toBe('dicts');
    });
    vi.unstubAllGlobals();
  });

  it('clears chat panel after confirming Start Again', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    await renderOfficeHoursView();
    mockFetch.mockReturnValueOnce(makeExerciseResponse());
    injectMessage(makeServerChatMessage({ conv_id: 'office_hours-test-id', content: 'should be gone' }));
    expect(screen.getByText('should be gone')).toBeInTheDocument();
    await user.click(screen.getByText('Start Again'));
    await waitFor(() =>
      expect(screen.queryByText('should be gone')).toBeNull()
    );
    vi.unstubAllGlobals();
  });

  it('does nothing when confirm returns false', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => false);
    await renderOfficeHoursView();
    injectMessage(makeServerChatMessage({ conv_id: 'office_hours-test-id', content: 'keep this' }));
    mockSend.mockClear();
    await user.click(screen.getByText('Start Again'));
    expect(mockSend).not.toHaveBeenCalled();
    expect(screen.getByText('keep this')).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});

describe('OfficeHoursView — Leave Session', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('renders the Leave Session button', async () => {
    await renderOfficeHoursView();
    expect(screen.getByRole('button', { name: /leave session/i })).toBeInTheDocument();
  });

  it('shows "Return to exercise configuration" only when test-driving (exercise.testDraftId set)', async () => {
    await renderOfficeHoursView();
    expect(
      screen.queryByRole('button', { name: /return to exercise configuration/i }),
    ).not.toBeInTheDocument();
  });

  it('return-to-config button navigates to exercise-config in test mode', async () => {
    const user = userEvent.setup();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    await renderOfficeHoursView({ exercise: { ...MOCK_EXERCISE, testDraftId: 42 } });
    await user.click(screen.getByRole('button', { name: /return to exercise configuration/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(events.map((e) => e.detail.route)).toContain('exercise-config');
  });

  it("clicking Leave Session shows modal with Still in progress and I'm finished options", async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /still in progress/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /I'm finished/i })).toBeInTheDocument();
  });

  it("clicking Still in progress navigates to user-home when no routeState exercise", async () => {
    const user = userEvent.setup();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    await renderOfficeHoursView({ exercise: undefined });
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /still in progress/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'office_hours-test-id',
        status: 'in_progress',
      })
    );
    expect(events).toHaveLength(1);
    expect(events[0].detail.route).toBe('user-home');
  });

  it('clicking I\'ll be back navigates to persona-select when routeState has exercise', async () => {
    const user = userEvent.setup();
    const exercise = {
      id: 5,
      kind: 'ta_office_hours',
      title: 'My Exercise',
      topics: null,
      ta_topics: [{ uid: 'topic-a', question: 'Topic A?' }],
      persona_names: 'Alice',
      updated_at: '2026-01-01T00:00:00Z',
      allow_student_reset: true,
    };
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    const { OfficeHoursView } = await import('./OfficeHoursView');
    render(<OfficeHoursView routeState={{ convId: 'office_hours-route-id', exerciseId: 5, topicUid: 'lists', exercise }} />);
    await waitFor(() => screen.getByRole('textbox'));
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /still in progress/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'office_hours-route-id',
        status: 'in_progress',
      })
    );
    expect(events).toHaveLength(1);
    expect(events[0].detail.route).toBe('persona-select');
    expect(events[0].detail.state.exercise).toEqual(exercise);
  });
});

describe('OfficeHoursView — browser Back leaves in progress', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('sends end_session in_progress on popstate (no confirmation modal)', async () => {
    await renderOfficeHoursView();
    mockSend.mockClear();
    act(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'office_hours-test-id',
        status: 'in_progress',
      })
    );
    // The leave-confirmation modal must not appear.
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('OfficeHoursView — Ask mentor (modal)', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    mockGetMentorForParent.mockClear();
    vi.resetModules();
  });

  it('opens the mentor modal and joins keyed by the parent conv_id', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.click(screen.getByText('Ask mentor'));

    expect(await screen.findByRole('dialog', { name: 'Mentor chat' })).toBeInTheDocument();
    expect(mockGetMentorForParent).toHaveBeenCalledWith('office_hours-test-id');
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({
          type: 'join',
          conv_id: 'mentor-test-id',
          is_popup: true,
          parent_conv_id: 'office_hours-test-id',
        })
      )
    );
  });

  it('office hours sends no live code (no editor buffer)', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.click(screen.getByText('Ask mentor'));
    await screen.findByRole('dialog', { name: 'Mentor chat' });

    const join = mockSend.mock.calls
      .map((c) => c[0] as Record<string, unknown>)
      .find((m) => m.type === 'join' && m.conv_id === 'mentor-test-id');
    expect(join?.parent_code).toBeNull();
    expect(join?.parent_code_language).toBeNull();
  });

  it('closes the modal when the close button is clicked', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    await user.click(screen.getByText('Ask mentor'));
    await screen.findByRole('dialog', { name: 'Mentor chat' });

    await user.click(screen.getByRole('button', { name: 'Close mentor chat' }));
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Mentor chat' })).toBeNull()
    );
  });
});

describe('OfficeHoursView — no active exercise', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('shows no-exercise state when API returns null', async () => {
    vi.resetModules();
    mockFetch.mockReturnValueOnce(makeExerciseResponse(null));
    const { OfficeHoursView } = await import('./OfficeHoursView');
    render(<OfficeHoursView />);
    await waitFor(() =>
      expect(screen.getByText(/no active exercise/i)).toBeInTheDocument()
    );
  });
});

describe('OfficeHoursView — exercise_reset modal', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    mockSend.mockClear();
    vi.resetModules();
  });

  it('shows reset modal when exercise_reset WS message is received', async () => {
    await renderOfficeHoursView();
    injectMessage({ type: 'exercise_reset', message: 'Exercise updated by manager.' });
    await waitFor(() =>
      expect(screen.getByRole('dialog')).toBeInTheDocument()
    );
  });

  it('reset modal contains a Start New Session button', async () => {
    await renderOfficeHoursView();
    injectMessage({ type: 'exercise_reset', message: 'Exercise updated.' });
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /start new session/i })).toBeInTheDocument()
    );
  });

  it('clicking Start New Session fetches fresh exercise and sends join with new conv_id', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    injectMessage({ type: 'exercise_reset', message: 'Exercise updated.' });
    // Mock the fresh exercise fetch
    mockFetch.mockReturnValueOnce(makeExerciseResponse({ ...MOCK_EXERCISE, updated_at: '2026-02-01T00:00:00Z' }));
    mockSend.mockClear();
    await waitFor(() => screen.getByRole('button', { name: /start new session/i }));
    await user.click(screen.getByRole('button', { name: /start new session/i }));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join' })
      )
    );
  });
});

describe('OfficeHoursView — allow_student_reset', () => {
  beforeEach(() => {
    mockFetch.mockClear();
    mockSend.mockClear();
    vi.resetModules();
  });

  async function renderWithReset(allow_student_reset: boolean) {
    const exercise = { ...MOCK_EXERCISE, allow_student_reset };
    const { OfficeHoursView } = await import('./OfficeHoursView');
    render(
      <OfficeHoursView
        routeState={{
          convId: 'office_hours-test-id',
          exerciseId: exercise.id,
          exercise,
        }}
      />,
    );
    await waitFor(() => screen.getByRole('textbox'));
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

describe('OfficeHoursView — description modal', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  async function renderWithDescription(description: string | null) {
    const { OfficeHoursView } = await import('./OfficeHoursView');
    const result = render(
      <OfficeHoursView routeState={{ convId: 'office_hours-route-id', exercise: { description } } as never} />
    );
    await waitFor(() => screen.getByRole('textbox'));
    return result;
  }

  it('does not show About button when exercise has no description', async () => {
    await renderWithDescription(null);
    expect(screen.queryByRole('button', { name: /about/i })).toBeNull();
  });

  it('shows About button when exercise has a description', async () => {
    await renderWithDescription('Practice recursion with a helper AI.');
    expect(screen.getByRole('button', { name: /about/i })).toBeInTheDocument();
  });

  it('clicking About opens a dialog with the exercise description', async () => {
    const user = userEvent.setup();
    await renderWithDescription('Practice recursion with a helper AI.');
    await user.click(screen.getByRole('button', { name: /about/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Practice recursion with a helper AI.')).toBeInTheDocument();
  });

  it('renders the description as markdown', async () => {
    const user = userEvent.setup();
    const { container } = await renderWithDescription(
      '## Goal\n\n- trace the loop\n\n```python\nprint(1)\n```'
    );
    await user.click(screen.getByRole('button', { name: /about/i }));

    expect(screen.getByRole('heading', { name: 'Goal' })).toBeInTheDocument();
    expect(screen.getByRole('listitem')).toHaveTextContent('trace the loop');
    expect(container.querySelector('.modal--description pre code')).toHaveTextContent('print(1)');
  });

  it('clicking × closes the description modal', async () => {
    const user = userEvent.setup();
    await renderWithDescription('Practice recursion with a helper AI.');
    await user.click(screen.getByRole('button', { name: /about/i }));
    await user.click(screen.getByRole('button', { name: /close/i }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('OfficeHoursView — code history navigation', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it('seeds code history from history_snapshot code_history', async () => {
    await renderOfficeHoursView();
    injectMessage(
      makeHistorySnapshot('office_hours-test-id', [], [
        { language: 'python', content: 'print("v1")', ts: '2024-01-01T00:00:00Z' },
        { language: 'python', content: 'print("v2")', ts: '2024-01-01T00:00:01Z' },
      ])
    );
    // With 2 snapshots NavigatorCodePanel renders navigation arrows
    expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /forward/i })).toBeInTheDocument();
    // Index starts at last snapshot → label is "Current"
    expect(screen.getByText('Current')).toBeInTheDocument();
  });

  it('advances history index on code_update', async () => {
    await renderOfficeHoursView();
    injectMessage(makeCodeUpdate({ language: 'python', content: 'x = 1' }));
    // Single snapshot → no nav arrows, just "Current" label
    expect(screen.getByText('Current')).toBeInTheDocument();
    injectMessage(makeCodeUpdate({ language: 'python', content: 'x = 2' }));
    // Two snapshots → nav arrows appear
    expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument();
  });

  it('back navigation updates the displayed snapshot label', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    injectMessage(
      makeHistorySnapshot('office_hours-test-id', [], [
        { language: 'python', content: 'print("v1")', ts: '2024-01-01T00:00:00Z' },
        { language: 'python', content: 'print("v2")', ts: '2024-01-01T00:00:01Z' },
      ])
    );
    // At index 1 (latest), label is "Current"
    expect(screen.getByText('Current')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /back/i }));
    // Navigated to index 0 → label becomes "Step 1 of 2"
    expect(screen.getByText('Step 1 of 2')).toBeInTheDocument();
  });
});

describe("OfficeHoursView — I'm finished button", () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
  });

  it("I'm finished button sends end_session message", async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /I'm finished/i }));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'end_session',
        conv_id: 'office_hours-test-id',
        status: 'finished',
      })
    );
  });

  it("I'm finished button navigates to user-home when no routeState exercise", async () => {
    const user = userEvent.setup();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    await renderOfficeHoursView({ exercise: undefined });
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /I'm finished/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(events).toHaveLength(1);
    expect(events[0].detail.route).toBe('user-home');
  });

  it("I'm finished button navigates to persona-select when routeState has exercise", async () => {
    const user = userEvent.setup();
    const exercise = {
      id: 5,
      kind: 'ta_office_hours',
      title: 'My Exercise',
      topics: null,
      ta_topics: [{ uid: 'topic-a', question: 'Topic A?' }],
      persona_names: 'Alice',
      updated_at: '2026-01-01T00:00:00Z',
      allow_student_reset: true,
    };
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    const { OfficeHoursView } = await import('./OfficeHoursView');
    render(<OfficeHoursView routeState={{ convId: 'office_hours-route-id', exerciseId: 5, topicUid: 'lists', exercise }} />);
    await waitFor(() => screen.getByRole('textbox'));
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /leave session/i }));
    await user.click(screen.getByRole('button', { name: /I'm finished/i }));
    window.removeEventListener('mira:navigate', listener);
    expect(events).toHaveLength(1);
    expect(events[0].detail.route).toBe('persona-select');
    expect(events[0].detail.state.exercise).toEqual(exercise);
  });
});

describe('OfficeHoursView — streamed replies (chat_chunk / chat_done)', () => {
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
  });

  it('accumulates chunks into one growing Student bubble and finalizes on chat_done', async () => {
    await renderOfficeHoursView();
    injectMessage({ type: 'chat_chunk', conv_id: 'office_hours-test-id', sender: 'Student', delta: 'I would ' });
    injectMessage({ type: 'chat_chunk', conv_id: 'office_hours-test-id', sender: 'Student', delta: 'use a loop' });
    expect(screen.getByText('I would use a loop')).toBeInTheDocument();
    expect(screen.getAllByText('Student')).toHaveLength(1);

    injectMessage({ type: 'chat_done', conv_id: 'office_hours-test-id', ts: '2026-06-12T00:00:01Z' });
    injectMessage({ type: 'chat_chunk', conv_id: 'office_hours-test-id', sender: 'Student', delta: 'Next turn' });
    expect(screen.getAllByText('Student')).toHaveLength(2);
  });

  it('a reset chunk discards the pending bubble', async () => {
    await renderOfficeHoursView();
    injectMessage({ type: 'chat_chunk', conv_id: 'office_hours-test-id', sender: 'Student', delta: 'preamble text' });
    injectMessage({ type: 'chat_chunk', conv_id: 'office_hours-test-id', sender: 'Student', delta: '', reset: true });
    expect(screen.queryByText('preamble text')).not.toBeInTheDocument();
  });
});

describe('OfficeHoursView — message click to code snapshot', () => {
  it('clicking a message jumps the code panel to the snapshot as of that message', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    injectMessage(
      makeHistorySnapshot(
        'office_hours-test-id',
        [
          makeHistoryMessage({ role: 'assistant', content: 'first version', ts: '2024-01-01T00:00:01.000Z' }),
          makeHistoryMessage({ role: 'assistant', content: 'second version', ts: '2024-01-01T00:00:02.000Z' }),
        ],
        [
          { language: 'python', content: 'x = 1', ts: '2024-01-01T00:00:01.000Z' },
          { language: 'python', content: 'x = 2', ts: '2024-01-01T00:00:02.000Z' },
        ],
      ),
    );

    await waitFor(() => expect(screen.getByText('Current')).toBeInTheDocument());
    await user.click(screen.getByText('first version'));
    await waitFor(() => expect(screen.getByText('Step 1 of 2')).toBeInTheDocument());
  });
});

describe('OfficeHoursView — phone layout', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    mockSend.mockClear();
    mockFetch.mockClear();
    vi.resetModules();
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
    const { container } = await renderOfficeHoursView();
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Code' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Terminal' })).toBeInTheDocument();
    expect(container.querySelector('.left-col')!.classList.contains('hidden')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(false);
  });

  it('switches to the code panel when the Code toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = await renderOfficeHoursView();
    await user.click(screen.getByRole('button', { name: 'Code' }));
    const leftCol = container.querySelector('.left-col')!;
    expect(leftCol.classList.contains('hidden')).toBe(false);
    expect(leftCol.classList.contains('phone-code')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(true);
  });

  it('switches to the terminal panel when the Terminal toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = await renderOfficeHoursView();
    await user.click(screen.getByRole('button', { name: 'Terminal' }));
    expect(container.querySelector('.left-col')!.classList.contains('phone-terminal')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(true);
  });
});

describe('OfficeHoursView — run output carries its own budget', () => {
  beforeEach(() => { mockSend.mockClear(); });

  it('sends pending output as its own field, leaving the chat body as typed', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    injectMessage({ type: 'terminal_output', lines: [{ stream: 'stdout', text: 'boom' }] });
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'why did that happen?{Enter}');

    const chat = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chat).toHaveLength(1);
    expect(chat[0][0].content).toBe('why did that happen?');
    expect(chat[0][0].terminal_output).toBe('boom');
  });

  it('clips oversized output to its own budget, keeping both ends', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    injectMessage({
      type: 'terminal_output',
      lines: [{ stream: 'stdout', text: 'HEAD' + 'x'.repeat(6000) + 'TAIL' }],
    });
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'explain{Enter}');

    const output: string = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message')[0][0]
      .terminal_output;
    expect(output.length).toBeLessThanOrEqual(2000);
    expect(output.startsWith('HEAD')).toBe(true);
    expect(output.endsWith('TAIL')).toBe(true);
    expect(output).toContain('characters omitted');
  });

  it('sends no output field when nothing has been run', async () => {
    const user = userEvent.setup();
    await renderOfficeHoursView();
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'just asking{Enter}');

    const chat = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chat[0][0].terminal_output).toBeUndefined();
    expect(chat[0][0].content).toBe('just asking');
  });
});
