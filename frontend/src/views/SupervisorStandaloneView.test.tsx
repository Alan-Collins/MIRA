import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';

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
  getSupervisorStandaloneConvId: (index: number) => `supervisor-standalone-slot${index}`,
  freshSupervisorStandaloneConvId: (index: number) => `supervisor-standalone-fresh${index}`,
  getSupervisorConvId: () => 'supervisor-popup-id',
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
  { conv_id: 'supervisor-standalone-aaa', title: 'Existing Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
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
  const { SupervisorStandaloneView } = await import('./SupervisorStandaloneView');
  const result = render(<SupervisorStandaloneView />);
  await waitFor(() => screen.getByText('Existing Chat'));
  return result;
}

// ---------------------------------------------------------------------------

describe('SupervisorStandaloneView — layout', () => {
  it('renders a sidebar and a chat panel', async () => {
    await renderView();
    expect(screen.getByRole('button', { name: /new conversation/i })).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/message/i)).toBeInTheDocument();
  });
});

describe('SupervisorStandaloneView — conversation list', () => {
  it('fetches and displays existing conversations on mount', async () => {
    await renderView();
    expect(screen.getByText('Existing Chat')).toBeInTheDocument();
  });

  it('clicking an existing conversation sends a join for that conv_id', async () => {
    const user = userEvent.setup();
    // Two conversations: first is auto-selected on mount; click the second to trigger a new join
    mockFetch.mockReturnValueOnce(makeConversationsResponse([
      { conv_id: 'supervisor-standalone-aaa', title: 'Existing Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
      { conv_id: 'supervisor-standalone-bbb', title: 'Second Chat', created_at: '2024-01-02T00:00:00Z', last_message_at: '2024-01-02T12:00:00Z' },
    ]));
    const { SupervisorStandaloneView } = await import('./SupervisorStandaloneView');
    render(<SupervisorStandaloneView />);
    await waitFor(() => screen.getByText('Second Chat'));
    mockSend.mockClear();
    await user.click(screen.getByText('Second Chat'));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'supervisor-standalone-bbb' })
    );
  });

  it('clicking an existing conversation replays history via history_snapshot', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByText('Existing Chat'));
    injectMessage({
      type: 'history_snapshot',
      conv_id: 'supervisor-standalone-aaa',
      messages: [{ role: 'user', content: 'Hello from history', ts: '2024-01-01T12:00:00Z' }],
    });
    await waitFor(() => expect(screen.getByText('Hello from history')).toBeInTheDocument());
  });
});

describe('SupervisorStandaloneView — new conversation', () => {
  it('clicking New Conversation sends a join with a new conv_id', async () => {
    const user = userEvent.setup();
    await renderView();
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /new conversation/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    expect(joinCalls.length).toBeGreaterThan(0);
    expect(joinCalls[0][0].conv_id).toMatch(/^supervisor-standalone-/);
  });

  it('clicking New Conversation uses a fresh conv_id and never reuses an existing conversation', async () => {
    const user = userEvent.setup();
    // Existing conversation has the same ID that getSupervisorStandaloneConvId(0) would return.
    // The bug: handleNew calls getSupervisorStandaloneConvId(0) which returns 'supervisor-standalone-slot0',
    // matching the existing conversation rather than creating a new one.
    mockFetch.mockReturnValueOnce(makeConversationsResponse([
      { conv_id: 'supervisor-standalone-slot0', title: 'Old Chat', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T12:00:00Z' },
    ]));
    const { SupervisorStandaloneView } = await import('./SupervisorStandaloneView');
    render(<SupervisorStandaloneView />);
    await waitFor(() => screen.getByText('Old Chat'));
    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /new conversation/i }));
    const joinCalls = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    // With the bug, getSupervisorStandaloneConvId(0) returns 'supervisor-standalone-slot0'
    // (same as the active conv), so React bails out of the state update and no join is sent.
    expect(joinCalls.length).toBeGreaterThan(0);
    const newConvId = joinCalls[0][0].conv_id;
    // Must NOT reuse the existing conversation's conv_id
    expect(newConvId).not.toBe('supervisor-standalone-slot0');
    // Must use the fresh variant
    expect(newConvId).toBe('supervisor-standalone-fresh0');
  });
});

describe('SupervisorStandaloneView — disconnect banner', () => {
  it('shows the disconnect banner exactly once across multiple retry cycles', async () => {
    mockWsState.status = 'connected';
    mockFetch.mockReturnValueOnce(makeConversationsResponse());
    const { SupervisorStandaloneView } = await import('./SupervisorStandaloneView');
    const { rerender } = render(<SupervisorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));

    // First disconnect → should show one banner
    act(() => { mockWsState.status = 'disconnected'; });
    rerender(<SupervisorStandaloneView />);

    // Simulate a reconnect attempt (connecting → brief connected)
    act(() => { mockWsState.status = 'connecting'; });
    rerender(<SupervisorStandaloneView />);
    act(() => { mockWsState.status = 'connected'; });
    rerender(<SupervisorStandaloneView />);

    // Second disconnect → must NOT add a second banner
    act(() => { mockWsState.status = 'disconnected'; });
    rerender(<SupervisorStandaloneView />);

    const banners = screen.queryAllByText(/Connection lost/i);
    expect(banners).toHaveLength(1);
  });
});

describe('SupervisorStandaloneView — rename', () => {
  it('blurring a renamed title calls PATCH /conversations/{conv_id}', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeConversationsResponse());
    const { SupervisorStandaloneView } = await import('./SupervisorStandaloneView');
    render(<SupervisorStandaloneView />);
    await waitFor(() => screen.getByText('Existing Chat'));

    // The first conversation is already active on mount; one click enters rename mode
    await user.click(screen.getByText('Existing Chat'));

    mockFetch.mockReturnValueOnce(makePatchResponse('supervisor-standalone-aaa', 'Renamed'));
    const input = screen.getByRole('textbox', { name: /rename/i });
    await user.clear(input);
    await user.type(input, 'Renamed');
    await user.tab();

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/supervisor-standalone-aaa'),
        expect.objectContaining({ method: 'PATCH' }),
      )
    );
  });
});

describe('SupervisorStandaloneView — exercise_created message', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('writes the badge count to the kind-specific localStorage key', async () => {
    await renderView();
    injectMessage({ type: 'exercise_created', conv_id: 'supervisor-standalone-slot0', exercise_id: 1, title: 'Recursion Practice', kind: 'ta_office_hours' });
    expect(localStorage.getItem('aibil:new_exercise_badge:ta_office_hours')).toBe('1');
    expect(localStorage.getItem('aibil:new_exercise_badge:pair_coding')).toBeNull();
  });

  it('increments the kind-specific badge when called multiple times', async () => {
    localStorage.setItem('aibil:new_exercise_badge:ta_office_hours', '2');
    await renderView();
    injectMessage({ type: 'exercise_created', conv_id: 'supervisor-standalone-slot0', exercise_id: 2, title: 'Another Exercise', kind: 'ta_office_hours' });
    expect(localStorage.getItem('aibil:new_exercise_badge:ta_office_hours')).toBe('3');
  });

  it('writes to pair_coding key when exercise kind is pair_coding', async () => {
    await renderView();
    injectMessage({ type: 'exercise_created', conv_id: 'supervisor-standalone-slot0', exercise_id: 3, title: 'Coding Practice', kind: 'pair_coding' });
    expect(localStorage.getItem('aibil:new_exercise_badge:pair_coding')).toBe('1');
    expect(localStorage.getItem('aibil:new_exercise_badge:ta_office_hours')).toBeNull();
  });
});
