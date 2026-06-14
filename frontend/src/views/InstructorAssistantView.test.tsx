import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import { InstructorAssistantView } from './InstructorAssistantView';

let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockOnOpen = vi.fn((h: () => void) => { h(); return () => {}; });
const mockWsState = { status: 'connected' as 'connected' | 'disconnected' | 'connecting' };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: mockWsState.status, send: mockSend, onOpen: mockOnOpen };
  },
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUserRole: () => 'manager',
}));

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeConversationsResponse(convs = [
  {
    conv_id: 'manager-assistant-aaa',
    title: 'Existing Assistant Chat',
    created_at: '2024-01-01T00:00:00Z',
    last_message_at: '2024-01-01T12:00:00Z',
  },
]) {
  return Promise.resolve({ ok: true, json: () => Promise.resolve(convs) });
}

function makeCreateResponse(convId = 'manager-assistant-new') {
  return Promise.resolve({ ok: true, json: () => Promise.resolve({ conv_id: convId }) });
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
});

describe('InstructorAssistantView', () => {
  it('loads manager_assistant conversations on mount', async () => {
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      expect(init?.method).toBeUndefined();
      expect(url).toContain('/conversations?kind=manager_assistant');
      return makeConversationsResponse();
    });

    render(<InstructorAssistantView />);

    await waitFor(() => expect(screen.getByText('Existing Assistant Chat')).toBeInTheDocument());
    expect(screen.getAllByText(/Instructor Assistant/i).length).toBeGreaterThan(0);
  });

  it('starts a new manager_assistant conversation via POST /conversations', async () => {
    const user = userEvent.setup();
    mockFetch
      .mockImplementationOnce(() => makeConversationsResponse([]))
      .mockImplementationOnce((_url: string, init?: RequestInit) => {
        expect(init?.method).toBe('POST');
        expect(init?.body).toBe(JSON.stringify({ kind: 'manager_assistant' }));
        return makeCreateResponse('manager-assistant-created');
      });

    render(<InstructorAssistantView />);

    await waitFor(() =>
      expect(screen.getByRole('button', { name: /start new conversation/i })).toBeInTheDocument()
    );

    mockSend.mockClear();
    await user.click(screen.getByRole('button', { name: /start new conversation/i }));

    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'manager-assistant-created' }),
      )
    );
  });

  it('loads history for an existing conversation and sends chat messages on that conversation', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation(() => makeConversationsResponse());

    render(<InstructorAssistantView />);

    await waitFor(() => expect(screen.getByText('Existing Assistant Chat')).toBeInTheDocument());
    await user.click(screen.getByText('Existing Assistant Chat'));

    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'manager-assistant-aaa' }),
      )
    );

    injectMessage({
      type: 'history_snapshot',
      conv_id: 'manager-assistant-aaa',
      messages: [{ role: 'user', content: 'Prior manager question', ts: '2024-01-01T12:00:00Z' }],
      code_history: [],
    });

    await waitFor(() => expect(screen.getByText('Prior manager question')).toBeInTheDocument());

    mockSend.mockClear();
    await user.type(screen.getByPlaceholderText(/message/i), 'Need a cohort summary');
    await user.click(screen.getByRole('button', { name: /send/i }));

    expect(mockSend).toHaveBeenCalledWith({
      type: 'chat_message',
      conv_id: 'manager-assistant-aaa',
      content: 'Need a cohort summary',
    });
  });

  it('opens evidence links locally and can reopen the same item after close', async () => {
    const user = userEvent.setup();
    mockFetch
      .mockImplementationOnce(() => makeConversationsResponse())
      .mockImplementation(() =>
        Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve({
              conv_id: 'student-conv-1',
              user_id: '7',
              exercise_id: 1,
              session_kind: 'mentor_standalone',
              transcript_messages: [
                { role: 'user', content: 'help', ts: '2024-01-01T12:00:00Z' },
              ],
              summary_text: 'Evidence summary',
            }),
        }),
      );

    render(<InstructorAssistantView />);

    await waitFor(() => expect(screen.getByText('Existing Assistant Chat')).toBeInTheDocument());
    await user.click(screen.getByText('Existing Assistant Chat'));

    injectMessage({
      type: 'chat_message',
      conv_id: 'manager-assistant-aaa',
      sender: 'Instructor Assistant',
      content:
        '[Transcript](mira://evidence?conv_id=student-conv-1&user_id=7&tab=transcript)',
      timestamp: '2024-01-01T12:01:00Z',
    });

    const evidenceLink = await screen.findByRole('link', { name: 'Transcript' });
    await user.click(evidenceLink);

    expect(await screen.findByRole('dialog', { name: 'Evidence' })).toBeInTheDocument();
    expect(await screen.findByText('help')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/manager/analytics/evidence/student-conv-1'),
      expect.objectContaining({
        headers: { Authorization: 'Bearer test-token' },
      }),
    );

    await user.click(screen.getByRole('button', { name: 'Close evidence' }));
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Evidence' })).not.toBeInTheDocument(),
    );

    await user.click(screen.getByRole('link', { name: 'Transcript' }));
    expect(await screen.findByRole('dialog', { name: 'Evidence' })).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledTimes(3);
  });
});

describe('InstructorAssistantView — streamed replies (chat_chunk / chat_done)', () => {
  it('accumulates chunks into one growing bubble and finalizes on chat_done', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation(() => makeConversationsResponse());

    render(<InstructorAssistantView />);
    await waitFor(() => expect(screen.getByText('Existing Assistant Chat')).toBeInTheDocument());
    await user.click(screen.getByText('Existing Assistant Chat'));
    await waitFor(() =>
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'manager-assistant-aaa' }),
      )
    );

    injectMessage({ type: 'chat_chunk', conv_id: 'manager-assistant-aaa', sender: 'Manager Assistant', delta: 'Cohort ' });
    injectMessage({ type: 'chat_chunk', conv_id: 'manager-assistant-aaa', sender: 'Manager Assistant', delta: 'summary:' });
    expect(screen.getByText('Cohort summary:')).toBeInTheDocument();
    expect(screen.getAllByText('Manager Assistant')).toHaveLength(1);

    injectMessage({ type: 'chat_done', conv_id: 'manager-assistant-aaa', ts: '2026-06-12T00:00:01Z' });
    injectMessage({ type: 'chat_chunk', conv_id: 'manager-assistant-aaa', sender: 'Manager Assistant', delta: 'More detail' });
    expect(screen.getAllByText('Manager Assistant')).toHaveLength(2);
  });
});
