import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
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
  getMentorConvId: () => 'mentor-popup-id',
}));

// ---- auth mock -------------------------------------------------------------
vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'alice',
  getUserRole: () => 'user',
}));

// ---- fetch mock ------------------------------------------------------------
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeConversationsResponse(convs = [
  { conv_id: 'mentor-standalone-aaa', title: 'Existing Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
]) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve(convs) });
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
  mockWsState.status = 'connected';
  vi.stubGlobal('fetch', mockFetch);
  mockFetch.mockReset();
  vi.resetModules();
});

async function renderView() {
  mockFetch.mockReturnValueOnce(makeConversationsResponse());
  
  const result = render(<MentorStandaloneView />);
  await waitFor(() => screen.getByText('Existing Chat'));
  return result;
}

// ---------------------------------------------------------------------------

describe('MentorStandaloneView — layout', () => {
  it('renders a sidebar and a chat panel', async () => {
    await renderView();
    expect(screen.getByRole('button', { name: /new conversation/i })).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument();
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

  it('clicking an existing conversation replays history via history_snapshot', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByText('Existing Chat'));
    injectMessage({
      type: 'history_snapshot',
      conv_id: 'mentor-standalone-aaa',
      messages: [{ role: 'user', content: 'Hello from history', ts: '2024-01-01T12:00:00Z' }],
    });
    await waitFor(() => expect(screen.getByText('Hello from history')).toBeInTheDocument());
  });
});

describe('MentorStandaloneView — new conversation', () => {
  it('clicking New Conversation sends a join with a new conv_id', async () => {
    const user = userEvent.setup();
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /new conversation/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    expect(joinCalls.length).toBeGreaterThan(0);
    expect(joinCalls[0][0].conv_id).toMatch(/^mentor-standalone-/);
  });

  it('clicking New Conversation uses a fresh conv_id and never reuses an existing conversation', async () => {
    const user = userEvent.setup();
    // Existing conversation has the same ID that getMentorStandaloneConvId(0) would return.
    // The bug: handleNew calls getMentorStandaloneConvId(0) which returns 'mentor-standalone-slot0',
    // matching the existing conversation rather than creating a new one.
    mockFetch.mockReturnValueOnce(makeConversationsResponse([
      { conv_id: 'mentor-standalone-slot0', title: 'Old Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
    ]));
    
    render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Old Chat'));
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /new conversation/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    // With the bug, getMentorStandaloneConvId(0) returns 'mentor-standalone-slot0'
    // (same as the active conv), so React bails out of the state update and no join is sent.
    expect(joinCalls.length).toBeGreaterThan(0);
    const newConvId = joinCalls[0][0].conv_id;
    // Must NOT reuse the existing conversation's conv_id
    expect(newConvId).not.toBe('mentor-standalone-slot0');
    // Must use the fresh variant
    expect(newConvId).toBe('mentor-standalone-fresh0');
  });
});

describe('MentorStandaloneView — disconnect banner', () => {
  it('shows the disconnect banner exactly once across multiple retry cycles', async () => {
    mockWsState.status = 'connected';
    mockFetch.mockReturnValueOnce(makeConversationsResponse());
    
    const { rerender } = render(<MentorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));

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

    // The first conversation is already active on mount; one click enters rename mode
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

describe('MentorStandaloneView — delete conversation', () => {
  it('clicking trash button opens a confirmation dialog', async () => {
    const user = userEvent.setup();
    await renderView();
    const deleteBtn = screen.getByRole('button', { name: /delete conversation/i });
    await user.click(deleteBtn);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/cannot be undone/i)).toBeInTheDocument();
  });

  it('confirming delete calls DELETE /conversations/{conv_id} and removes conversation', async () => {
    const user = userEvent.setup();
    await renderView();
    const deleteBtn = screen.getByRole('button', { name: /delete conversation/i });
    await user.click(deleteBtn);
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
    const deleteBtn = screen.getByRole('button', { name: /delete conversation/i });
    await user.click(deleteBtn);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /cancel/i }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const deleteCalls = mockFetch.mock.calls.filter(
      (args) => (args[1] as RequestInit)?.method === 'DELETE'
    );
    expect(deleteCalls).toHaveLength(0);
  });
});

describe('MentorStandaloneView — exercise_created message', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('shows a system message when exercise_created is received', async () => {
    await renderView();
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
