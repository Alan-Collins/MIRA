import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, act, fireEvent, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import { MentorStandaloneView } from './MentorStandaloneView';

// ---- WebSocket mock --------------------------------------------------------
let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockOnOpen = vi.fn((h: () => void) => { h(); return () => {}; });
// Mutable so individual tests can drive status transitions via rerender()
const mockWsState = { status: 'connected' as 'connected' | 'disconnected' | 'connecting' };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: mockWsState.status, send: mockSend, onOpen: mockOnOpen };
  },
}));

// ---- convId mock -----------------------------------------------------------
vi.mock('../lib/convId', () => ({
  getMentorStandaloneConvId: (index: number) => `mentor-standalone-slot${index}`,
  freshMentorStandaloneConvId: (index: number) => `mentor-standalone-fresh${index}`,
}));

// ---- auth mock -------------------------------------------------------------
vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'alice',
  getUserRole: () => 'user',
}));

// ---- navigate mock ---------------------------------------------------------
const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

// ---- fetch mock ------------------------------------------------------------
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeConversationsResponse(convs = [
  { conv_id: 'mentor-standalone-aaa', title: 'Existing Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
]) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve(convs) });
}

function makePipelineStatusResponse(isRunning: boolean, awaitingSummary = 0) {
  return Promise.resolve({
    ok: true,
    json: () => Promise.resolve({ is_running: isRunning, awaiting_summary: awaitingSummary }),
  });
}

type ShareItem = {
  id: number;
  exercise_id: number;
  exercise_title: string;
  topic_uid: string | null;
  topic_question: string | null;
  conv_id: string | null;
  shared_at: string;
  has_summary: boolean;
};

function share(overrides: Partial<ShareItem> = {}): ShareItem {
  return {
    id: 1,
    exercise_id: 12,
    exercise_title: 'Recursion Drill',
    topic_uid: null,
    topic_question: null,
    conv_id: null,
    shared_at: '2024-01-01T00:00:00Z',
    has_summary: false,
    ...overrides,
  };
}

function makePendingSharesResponse(items: ShareItem[] = []) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve({ count: items.length, items }) });
}

function makeStartReviewResponse(convId = 'mentor-standalone-review') {
  return Promise.resolve({ ok: true, json: () => Promise.resolve({ conv_id: convId }) });
}

function makePatchResponse(conv_id: string, title: string) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve({ conv_id, title }) });
}

function injectMessage(msg: ServerMessage) {
  act(() => capturedOnMessage(msg));
}

beforeEach(() => {
  mockSend.mockClear();
  mockOnOpen.mockClear();
  mockNavigate.mockClear();
  mockWsState.status = 'connected';
  vi.stubGlobal('fetch', mockFetch);
  mockFetch.mockReset();
  vi.resetModules();
});

async function renderView() {
  mockFetch.mockImplementation((url: string) => {
    if (url.includes('pipeline-status')) return makePipelineStatusResponse(false);
    if (url.includes('/mentor/pending-shares')) return makePendingSharesResponse();
    return makeConversationsResponse();
  });

  const result = render(<MentorStandaloneView />);
  await waitFor(() => screen.getByText('Existing Chat'));
  return result;
}

// ---------------------------------------------------------------------------

describe('MentorStandaloneView — layout', () => {
  it('renders a sidebar and splash on mount, then shows chat after selecting a conversation', async () => {
    await renderView();
    expect(screen.getByRole('button', { name: /^new conversation$/i })).toBeInTheDocument();
    // Splash shown initially (no active conv)
    expect(screen.getByRole('button', { name: /start new conversation/i })).toBeInTheDocument();
    // Activate a conversation → chat panel appears
    act(() => { fireEvent.click(screen.getByText('Existing Chat')); });
    await waitFor(() => expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument());
  });
});

describe('MentorStandaloneView — conversation list', () => {
  it('fetches and displays existing conversations on mount', async () => {
    await renderView();
    expect(screen.getByText('Existing Chat')).toBeInTheDocument();
  });

  it('clicking an existing conversation sends a join for that conv_id', async () => {
    const user = userEvent.setup();
    // Two conversations: first is auto-selected on mount; click the second to trigger a new join
    mockFetch.mockReturnValueOnce(makeConversationsResponse([
      { conv_id: 'mentor-standalone-aaa', title: 'Existing Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
      { conv_id: 'mentor-standalone-bbb', title: 'Second Chat', created_at: '2024-01-02T00:00:00Z', last_message_at: '2024-01-02T12:00:00Z' },
    ]));
    
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Second Chat'));
    mockSend.mockClear();
    await user.click(screen.getByText('Second Chat'));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'mentor-standalone-bbb' })
    );
  });

  it('updates a sidebar title in place when conversation_title arrives (no refetch)', async () => {
    await renderView();
    expect(screen.getByText('Existing Chat')).toBeInTheDocument();
    const fetchCallsBefore = mockFetch.mock.calls.length;

    injectMessage({ type: 'conversation_title', conv_id: 'mentor-standalone-aaa', title: 'Recursion Basics' });

    await waitFor(() => expect(screen.getByText('Recursion Basics')).toBeInTheDocument());
    expect(screen.queryByText('Existing Chat')).not.toBeInTheDocument();
    // No conversation-list refetch was triggered by the title update.
    expect(mockFetch.mock.calls.length).toBe(fetchCallsBefore);
  });

  it('clicking an existing conversation replays history via history_snapshot', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByText('Existing Chat'));
    injectMessage({
      type: 'history_snapshot',
      conv_id: 'mentor-standalone-aaa',
      messages: [{ role: 'user', content: 'Hello from history', ts: '2024-01-01T12:00:00Z' }],
      code_history: [],
    });
    await waitFor(() => expect(screen.getByText('Hello from history')).toBeInTheDocument());
  });
});

describe('MentorStandaloneView — new conversation', () => {
  it('clicking New Conversation sends a join with a new conv_id', async () => {
    const user = userEvent.setup();
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /^new conversation$/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    expect(joinCalls.length).toBeGreaterThan(0);
    expect(joinCalls[0][0].conv_id).toMatch(/^mentor-standalone-/);
  });

  it('clicking New Conversation uses a fresh conv_id and never reuses an existing conversation', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeConversationsResponse([
      { conv_id: 'mentor-standalone-slot0', title: 'Old Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
    ]));

    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Old Chat'));
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /^new conversation$/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    expect(joinCalls.length).toBeGreaterThan(0);
    const newConvId = joinCalls[0][0].conv_id;
    expect(newConvId).not.toBe('mentor-standalone-slot0');
    expect(newConvId).toBe('mentor-standalone-fresh0');
  });
});

describe('MentorStandaloneView — review queue', () => {
  it('hides the review queue button when there are no pending shares', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false);
      if (url.includes('/mentor/pending-shares')) return makePendingSharesResponse();
      return makeConversationsResponse([]);
    });

    render(<MentorStandaloneView />);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /start new conversation/i })).toBeInTheDocument()
    );
    expect(screen.queryByRole('button', { name: /review queue/i })).not.toBeInTheDocument();
  });

  it('shows the review queue button with a count when pending shares exist', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false);
      if (url.includes('/mentor/pending-shares'))
        return makePendingSharesResponse([share({ id: 1 }), share({ id: 2 })]);
      return makeConversationsResponse([]);
    });

    render(<MentorStandaloneView />);

    // Reachable from both the splash and the sidebar header.
    const buttons = await screen.findAllByRole('button', { name: /review queue \(2\)/i });
    expect(buttons.length).toBeGreaterThan(0);
  });

  it('opening the queue and starting a review opens the returned conversation', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false);
      if (url.includes('/mentor/pending-shares'))
        return makePendingSharesResponse([share({ id: 7, exercise_title: 'Recursion Drill' })]);
      if (url.includes('/mentor/start-review') && opts?.method === 'POST') {
        return makeStartReviewResponse('mentor-standalone-review');
      }
      return makeConversationsResponse([]);
    });
    render(<MentorStandaloneView />);
    const [queueButton] = await screen.findAllByRole('button', { name: /review queue \(1\)/i });
    await user.click(queueButton);

    // Modal lists the shared exercise.
    expect(await screen.findByRole('dialog', { name: /review queue/i })).toBeInTheDocument();
    expect(screen.getByText('Recursion Drill')).toBeInTheDocument();
    mockSend.mockClear();

    await user.click(screen.getByRole('button', { name: /start review/i }));

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/mentor/start-review'),
        expect.objectContaining({ method: 'POST' }),
      )
    );
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'mentor-standalone-review' }),
      )
    );
    // Queue emptied → its entry button is gone.
    expect(screen.queryByRole('button', { name: /review queue/i })).not.toBeInTheDocument();
  });

  it('disables Start review while the summarization pipeline is running', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(true);
      if (url.includes('/mentor/pending-shares'))
        return makePendingSharesResponse([share({ id: 7 })]);
      return makeConversationsResponse([]);
    });
    render(<MentorStandaloneView />);
    const [queueButton] = await screen.findAllByRole('button', { name: /review queue \(1\)/i });
    await user.click(queueButton);

    expect(await screen.findByRole('button', { name: /start review/i })).toBeDisabled();
  });
});

describe('MentorStandaloneView — disconnect banner', () => {
  it('shows the disconnect banner exactly once across multiple retry cycles', async () => {
    mockWsState.status = 'connected';
    mockFetch.mockReturnValueOnce(makeConversationsResponse());

    const { rerender } = render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    // Activate a conversation so the chat panel renders and can show the banner
    act(() => { fireEvent.click(screen.getByText('Existing Chat')); });
    await waitFor(() => expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument());

    // First disconnect → should show one banner
    act(() => { mockWsState.status = 'disconnected'; });
    rerender(<MentorStandaloneView />);

    // Simulate a reconnect attempt (connecting → brief connected)
    act(() => { mockWsState.status = 'connecting'; });
    rerender(<MentorStandaloneView />);
    act(() => { mockWsState.status = 'connected'; });
    rerender(<MentorStandaloneView />);

    // Second disconnect → must NOT add a second banner
    act(() => { mockWsState.status = 'disconnected'; });
    rerender(<MentorStandaloneView />);

    const banners = screen.queryAllByText(/Connection lost/i);
    expect(banners).toHaveLength(1);
  });
});

describe('MentorStandaloneView — rename', () => {
  it('blurring a renamed title calls PATCH /conversations/{conv_id}', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeConversationsResponse());

    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));

    // First click selects the conversation (no auto-select on mount)
    await user.click(screen.getByText('Existing Chat'));
    // Second click enters rename mode (conv is now active)
    await user.click(screen.getByText('Existing Chat'));

    mockFetch.mockReturnValueOnce(makePatchResponse('mentor-standalone-aaa', 'Renamed'));
    const input = screen.getByRole('textbox', { name: /rename/i });
    await user.clear(input);
    await user.type(input, 'Renamed');
    await user.tab();

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/mentor-standalone-aaa'),
        expect.objectContaining({ method: 'PATCH' }),
      )
    );
  });
});

async function openRowMenu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: /conversation actions/i }));
}

describe('MentorStandaloneView — delete conversation', () => {
  it('the row menu Delete item opens a confirmation dialog', async () => {
    const user = userEvent.setup();
    await renderView();
    await openRowMenu(user);
    await user.click(screen.getByRole('menuitem', { name: /delete conversation/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument();
  });

  it('confirming delete calls DELETE /conversations/{conv_id} and removes conversation', async () => {
    const user = userEvent.setup();
    await renderView();
    await openRowMenu(user);
    await user.click(screen.getByRole('menuitem', { name: /delete conversation/i }));
    mockFetch.mockReturnValueOnce(Promise.resolve({ ok: true, json: () => Promise.resolve(null) }));
    await user.click(screen.getByRole('button', { name: /^delete$/i }));
    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/mentor-standalone-aaa'),
        expect.objectContaining({ method: 'DELETE' })
      )
    );
    await waitFor(() => expect(screen.queryByText('Existing Chat')).not.toBeInTheDocument());
  });

  it('cancelling delete closes dialog without calling DELETE', async () => {
    const user = userEvent.setup();
    await renderView();
    await openRowMenu(user);
    await user.click(screen.getByRole('menuitem', { name: /delete conversation/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /cancel/i }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const deleteCalls = mockFetch.mock.calls.filter(
      (args) => (args[1] as RequestInit)?.method === 'DELETE'
    );
    expect(deleteCalls).toHaveLength(0);
  });
});

describe('MentorStandaloneView — conversation menu', () => {
  it('Star item PUTs /conversations/{conv_id}/starred', async () => {
    const user = userEvent.setup();
    await renderView();
    await openRowMenu(user);
    mockFetch.mockReturnValueOnce(Promise.resolve({ ok: true, json: () => Promise.resolve({ starred: true }) }));
    await user.click(screen.getByRole('menuitem', { name: /^star$/i }));
    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/mentor-standalone-aaa/starred'),
        expect.objectContaining({ method: 'PUT' }),
      ),
    );
  });

  it('Report an issue submits a conversation-scoped issue report', async () => {
    const user = userEvent.setup();
    await renderView();
    await openRowMenu(user);
    await user.click(screen.getByRole('menuitem', { name: /report an issue/i }));
    const dialog = await screen.findByRole('dialog', { name: /report an issue/i });
    await user.type(within(dialog).getByRole('textbox', { name: /title/i }), 'Bad hint');
    mockFetch.mockReturnValueOnce(Promise.resolve({ ok: true, json: () => Promise.resolve({ id: 1 }) }));
    await user.click(within(dialog).getByRole('button', { name: /send/i }));
    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/mentor-standalone-aaa/issue-reports'),
        expect.objectContaining({ method: 'POST' }),
      ),
    );
  });

  it('Copy conversation ID writes the conv id to the clipboard', async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    await renderView();
    await openRowMenu(user);
    await user.click(screen.getByRole('menuitem', { name: /copy conversation id/i }));
    expect(writeText).toHaveBeenCalledWith('mentor-standalone-aaa');
  });
});

describe('MentorStandaloneView — exercise_created message', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('shows a system message when exercise_created is received', async () => {
    await renderView();
    // Activate a conversation so the ChatPanel renders and can display system messages
    act(() => { fireEvent.click(screen.getByText('Existing Chat')); });
    await waitFor(() => expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument());
    injectMessage({ type: 'exercise_created', conv_id: 'mentor-standalone-slot0', exercise_id: 1, title: 'Recursion Practice', kind: 'ta_office_hours' });
    await waitFor(() =>
      expect(screen.getByText(/Exercise created.*Recursion Practice/i)).toBeInTheDocument()
    );
  });

  it('does NOT write to localStorage when exercise_created is received', async () => {
    await renderView();
    injectMessage({ type: 'exercise_created', conv_id: 'mentor-standalone-slot0', exercise_id: 1, title: 'Recursion Practice', kind: 'ta_office_hours' });
    expect(localStorage.getItem('mira:new_exercise_badge:ta_office_hours')).toBeNull();
    expect(localStorage.getItem('mira:new_exercise_badge:pair_coding')).toBeNull();
  });
});

describe('MentorStandaloneView — pipeline gate', () => {
  it('New Conversation button is enabled when pipeline is not running', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false);
      return makeConversationsResponse();
    });
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    const btn = screen.getByRole('button', { name: /^new conversation$/i });
    expect(btn).not.toBeDisabled();
  });

  it('New Conversation button is disabled when pipeline is running', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(true);
      return makeConversationsResponse();
    });
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /^new conversation$/i })).toBeDisabled()
    );
  });

  it('Start new conversation button on splash is disabled when pipeline is running', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(true);
      return makeConversationsResponse([]);
    });
    render(<MentorStandaloneView />);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /start new conversation/i })).toBeDisabled()
    );
  });

  it('New Conversation button is wrapped in a Tooltip when disabled due to pipeline', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(true);
      return makeConversationsResponse();
    });
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    const btn = await waitFor(() => {
      const b = screen.getByRole('button', { name: /^new conversation$/i });
      expect(b).toBeDisabled();
      return b;
    });
    // The button should be inside a tooltip-wrapper span (Tooltip component)
    const wrapper = btn.closest('.tooltip-wrapper');
    expect(wrapper).not.toBeNull();
  });
});

describe('MentorStandaloneView — splash screen', () => {
  it('shows splash screen (not chat) on mount before any conversation is selected', async () => {
    mockFetch.mockReturnValueOnce(makeConversationsResponse());
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat')); // sidebar loads
    // splash should show because activeConvId is null
    expect(screen.getByText(/start new conversation/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /start new conversation/i })).toBeInTheDocument();
  });

  it('shows splash when conversation list is empty', async () => {
    mockFetch.mockReturnValueOnce(makeConversationsResponse([]));
    render(<MentorStandaloneView />);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /start new conversation/i })).toBeInTheDocument()
    );
    // No sidebar conversations either
    expect(screen.queryByText('Existing Chat')).not.toBeInTheDocument();
  });

  it('clicking "Start new conversation" on splash sends a join', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeConversationsResponse());
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /start new conversation/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    expect(joinCalls.length).toBeGreaterThan(0);
    expect(joinCalls[0][0].conv_id).toMatch(/^mentor-standalone-/);
  });

  it('clicking an existing conversation in the sidebar switches to chat view', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeConversationsResponse());
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    await user.click(screen.getByText('Existing Chat'));
    // Chat input should now be visible (from ChatPanel)
    await waitFor(() =>
      expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument()
    );
  });

  it('Home button calls navigate to user-home', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeConversationsResponse([]));
    render(<MentorStandaloneView />);
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /home/i })).toBeInTheDocument()
    );
    await user.click(screen.getByRole('button', { name: /home/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home');
  });
});

describe('MentorStandaloneView — initialConvId', () => {
  it('joins the initial conversation instead of showing the splash', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false);
      if (url.includes('/mentor/pending-shares')) return makePendingSharesResponse();
      return makeConversationsResponse();
    });

    render(<MentorStandaloneView initialConvId="mentor-standalone-from-debrief" />);

    await waitFor(() => {
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'mentor-standalone-from-debrief' }),
      );
    });
    expect(screen.queryByRole('button', { name: /start new conversation/i })).not.toBeInTheDocument();
  });
});

describe('MentorStandaloneView — streamed replies (chat_chunk / chat_done)', () => {
  it('accumulates chunks into one growing Mentor bubble and finalizes on chat_done', async () => {
    await renderView();
    act(() => { fireEvent.click(screen.getByText('Existing Chat')); });
    await waitFor(() => expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument());

    injectMessage({ type: 'chat_chunk', conv_id: 'mentor-standalone-aaa', sender: 'Mentor', delta: 'Good ' });
    injectMessage({ type: 'chat_chunk', conv_id: 'mentor-standalone-aaa', sender: 'Mentor', delta: 'question.' });
    expect(screen.getByText('Good question.')).toBeInTheDocument();
    expect(screen.getAllByText('Mentor')).toHaveLength(1);

    injectMessage({ type: 'chat_done', conv_id: 'mentor-standalone-aaa', ts: '2026-06-12T00:00:01Z' });
    injectMessage({ type: 'chat_chunk', conv_id: 'mentor-standalone-aaa', sender: 'Mentor', delta: 'Another reply' });
    expect(screen.getAllByText('Mentor')).toHaveLength(2);
  });

  it('ignores chunks for an inactive conversation', async () => {
    await renderView();
    act(() => { fireEvent.click(screen.getByText('Existing Chat')); });
    await waitFor(() => expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument());

    injectMessage({ type: 'chat_chunk', conv_id: 'mentor-standalone-other', sender: 'Mentor', delta: 'not ours' });
    expect(screen.queryByText('not ours')).not.toBeInTheDocument();
  });
});

describe('MentorStandaloneView — phone layout', () => {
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

  it('renders a History|Chat toggle and shows the chat panel by default', async () => {
    const { container } = await renderView();
    expect(screen.getByRole('button', { name: 'History' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(container.querySelector('.mentor-standalone-body')!.classList.contains('phone-show-chat')).toBe(true);
  });

  it('shows the history sidebar when the History toggle is tapped', async () => {
    const user = userEvent.setup();
    const { container } = await renderView();
    await user.click(screen.getByRole('button', { name: 'History' }));
    expect(container.querySelector('.mentor-standalone-body')!.classList.contains('phone-show-history')).toBe(true);
  });

  it('jumps back to the chat panel when a conversation is selected from history', async () => {
    const user = userEvent.setup();
    const { container } = await renderView();
    await user.click(screen.getByRole('button', { name: 'History' }));
    act(() => { fireEvent.click(screen.getByText('Existing Chat')); });
    expect(container.querySelector('.mentor-standalone-body')!.classList.contains('phone-show-chat')).toBe(true);
  });
});

describe('MentorStandaloneView — deferred summary warning', () => {
  it('warns but does not block when sessions await a batched summary', async () => {
    // A queued summary can take hours, so blocking the mentor on it would lock
    // the student out. The warning tells them the mentor may be behind.
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false, 2);
      return makeConversationsResponse();
    });
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));

    expect(screen.getByRole('button', { name: /^new conversation$/i })).not.toBeDisabled();
    await waitFor(() => expect(screen.getByRole('img', { name: /awaiting summary/i })).toBeInTheDocument());
  });

  it('shows no warning when nothing is awaiting summary', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(false, 0);
      return makeConversationsResponse();
    });
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    expect(screen.queryByRole('img', { name: /awaiting summary/i })).toBeNull();
  });

  it('a running pipeline still blocks, taking priority over the warning', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url.includes('pipeline-status')) return makePipelineStatusResponse(true, 1);
      return makeConversationsResponse();
    });
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /^new conversation$/i })).toBeDisabled()
    );
  });
});
