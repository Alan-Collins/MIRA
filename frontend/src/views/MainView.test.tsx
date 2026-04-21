import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import type { ServerMessage } from '../lib/protocol';
import {
  makeHistorySnapshot,
  makeHistoryMessage,
  makeServerChatMessage,
  makeCodeUpdate,
  makeDiffUpdate,
  makeTerminalOutput,
  makeTerminalClear,
  makeCodeClear,
  makeSystemMessage,
} from '../test/fixtures';

// Capture the onMessage callback so tests can inject server messages directly.
let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
let mockStatus: 'connecting' | 'connected' | 'disconnected' = 'connected';

// Stable reference — mimics useCallback([], []) in the real hook so that
// useJoinOnOpen's effect does not re-fire on every re-render.
const mockOnOpen = (h: () => void) => { h(); return () => {}; };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: mockStatus, send: mockSend, onOpen: mockOnOpen };
  },
}));

// Fix convId to avoid localStorage / URL interactions
vi.mock('../hooks/useConvId', () => ({
  useConvId: () => ({ convId: 'main-test-id', isPopup: false, parentConvId: null }),
}));

// Fix supervisor convId
vi.mock('../lib/convId', () => ({
  getMainConvId: () => 'main-test-id',
  getSupervisorConvId: () => 'supervisor-test-id',
}));

async function renderMainView() {
  // Dynamic import so mocks above are applied
  const { MainView } = await import('./MainView');
  return render(<MainView />);
}

function injectMessage(msg: ServerMessage) {
  act(() => capturedOnMessage(msg));
}

describe('MainView — protocol dispatch', () => {
  beforeEach(() => {
    mockSend.mockClear();
    vi.resetModules();
  });

  it('history_snapshot with matching conv_id seeds the chat history', async () => {
    await renderMainView();
    injectMessage(
      makeHistorySnapshot('main-test-id', [
        makeHistoryMessage({ role: 'assistant', content: 'Seeded message' }),
      ])
    );
    expect(screen.getByText('Seeded message')).toBeInTheDocument();
  });

  it('history_snapshot with non-matching conv_id is ignored', async () => {
    await renderMainView();
    injectMessage(
      makeHistorySnapshot('other-conv', [
        makeHistoryMessage({ role: 'assistant', content: 'Should not appear' }),
      ])
    );
    expect(screen.queryByText('Should not appear')).toBeNull();
  });

  it('chat_message with matching conv_id appends a peer bubble', async () => {
    await renderMainView();
    injectMessage(makeServerChatMessage({ conv_id: 'main-test-id', content: 'Hi from peer' }));
    expect(screen.getByText('Hi from peer')).toBeInTheDocument();
  });

  it('chat_message with non-matching conv_id is ignored', async () => {
    await renderMainView();
    injectMessage(makeServerChatMessage({ conv_id: 'other-conv', content: 'Ignored message' }));
    expect(screen.queryByText('Ignored message')).toBeNull();
  });

  it('code_update populates the filename badge', async () => {
    await renderMainView();
    injectMessage(makeCodeUpdate({ filename: 'solution.py' }));
    expect(screen.getByText('solution.py')).toBeInTheDocument();
  });

  it('diff_update populates the filename badge', async () => {
    await renderMainView();
    injectMessage(makeDiffUpdate({ filename: 'changed.py' }));
    expect(screen.getByText('changed.py')).toBeInTheDocument();
  });

  it('terminal_output appends lines to the terminal panel', async () => {
    await renderMainView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'Hello stdout' }]));
    expect(screen.getByText('Hello stdout')).toBeInTheDocument();
  });

  it('terminal_clear removes all terminal lines', async () => {
    await renderMainView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'output line' }]));
    injectMessage(makeTerminalClear());
    expect(screen.queryByText('output line')).toBeNull();
  });

  it('code_clear resets the code panel to empty (default filename)', async () => {
    await renderMainView();
    injectMessage(makeCodeUpdate({ filename: 'edited.py' }));
    injectMessage(makeCodeClear());
    expect(screen.queryByText('edited.py')).toBeNull();
  });

  it('system message is appended as a system entry in chat', async () => {
    await renderMainView();
    injectMessage(makeSystemMessage('Connection established'));
    expect(screen.getByText('Connection established')).toBeInTheDocument();
  });

  it('join is not re-sent when a chat_message arrives and causes a re-render', async () => {
    await renderMainView();
    const joinsAfterMount = mockSend.mock.calls.filter((c) => c[0].type === 'join').length;
    injectMessage(makeServerChatMessage({ conv_id: 'main-test-id', content: 'Hi' }));
    const joinsAfterMessage = mockSend.mock.calls.filter((c) => c[0].type === 'join').length;
    expect(joinsAfterMessage).toBe(joinsAfterMount);
  });
});

describe('MainView — join on open', () => {
  beforeEach(() => {
    mockSend.mockClear();
    vi.resetModules();
  });

  it('sends a join message when WebSocket opens', async () => {
    await renderMainView();
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'join', conv_id: 'main-test-id', is_popup: false })
    );
  });
});

describe('MainView — handleSend', () => {
  beforeEach(() => {
    mockSend.mockClear();
    vi.resetModules();
  });

  it('appends user entry to chat when a message is sent', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    await renderMainView();
    await user.type(screen.getByRole('textbox'), 'Hello there{Enter}');
    expect(screen.getByText('Hello there')).toBeInTheDocument();
  });

  it('sends chat_message over WebSocket when a message is sent', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    await renderMainView();
    mockSend.mockClear(); // clear the join message
    await user.type(screen.getByRole('textbox'), 'test msg{Enter}');
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'chat_message', conv_id: 'main-test-id', content: 'test msg' })
    );
  });
});

describe('MainView — handleClearChat', () => {
  beforeEach(() => {
    mockSend.mockClear();
    vi.resetModules();
  });

  it('clears chat and sends chat_cleared when confirmed', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => true);
    await renderMainView();
    injectMessage(makeServerChatMessage({ conv_id: 'main-test-id', content: 'some message' }));
    mockSend.mockClear();
    await user.click(screen.getByText('Clear chat'));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'chat_cleared', conv_id: 'main-test-id' })
    );
    vi.unstubAllGlobals();
  });

  it('does nothing when confirm returns false', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    vi.stubGlobal('confirm', () => false);
    await renderMainView();
    injectMessage(makeServerChatMessage({ conv_id: 'main-test-id', content: 'keep this' }));
    mockSend.mockClear();
    await user.click(screen.getByText('Clear chat'));
    expect(mockSend).not.toHaveBeenCalled();
    expect(screen.getByText('keep this')).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});

describe('MainView — Leave Exercise', () => {
  beforeEach(() => {
    mockSend.mockClear();
    vi.resetModules();
  });

  it('renders the Leave Exercise button', async () => {
    await renderMainView();
    expect(screen.getByRole('button', { name: /leave exercise/i })).toBeInTheDocument();
  });

  it('clicking Leave Exercise dispatches aibil:navigate with user-home', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('aibil:navigate', listener);
    await renderMainView();
    await user.click(screen.getByRole('button', { name: /leave exercise/i }));
    window.removeEventListener('aibil:navigate', listener);
    expect(events).toHaveLength(1);
    expect(events[0].detail).toBe('user-home');
  });
});

describe('MainView — openSupervisor', () => {
  beforeEach(() => {
    mockSend.mockClear();
    vi.resetModules();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('calls window.open with popup=1 and correct conv params', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    const mockOpen = vi.fn(() => ({ focus: vi.fn() } as unknown as Window));
    vi.stubGlobal('open', mockOpen);
    await renderMainView();
    await user.click(screen.getByText('Ask supervisor'));
    expect(mockOpen).toHaveBeenCalledWith(
      expect.stringContaining('popup=1'),
      expect.any(String),
      expect.any(String)
    );
    expect(mockOpen.mock.calls[0][0]).toContain('supervisor-test-id');
    expect(mockOpen.mock.calls[0][0]).toContain('main-test-id');
  });

  it('alerts the user if window.open returns null (popup blocked)', async () => {
    const userEvent = (await import('@testing-library/user-event')).default;
    const user = userEvent.setup();
    vi.stubGlobal('open', vi.fn(() => null));
    const mockAlert = vi.fn();
    vi.stubGlobal('alert', mockAlert);
    await renderMainView();
    await user.click(screen.getByText('Ask supervisor'));
    expect(mockAlert).toHaveBeenCalledWith(expect.stringContaining('Popup blocked'));
  });
});
