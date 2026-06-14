import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useWebSocket, openWebSocket } from './useWebSocket';
import { installMockWebSocket, lastWs } from '../test/wsTestUtils';
import { makeServerChatMessage } from '../test/fixtures';

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));
vi.mock('../lib/auth', () => ({ getToken: vi.fn(() => 'jwt-123'), clearToken: vi.fn() }));

import { navigate } from '../lib/navigate';
import { clearToken } from '../lib/auth';

const TEST_URL = 'ws://localhost:8765/ws';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function ticketOk(ticket = 'tkt-abc') {
  return { ok: true, status: 200, json: async () => ({ ticket }) };
}

/**
 * Flush the async connect path: connect() awaits the ticket fetch and the JSON
 * body before constructing the WebSocket, so a synchronous render leaves
 * `lastWs` null until these microtasks drain. Works under fake timers too —
 * microtasks aren't faked.
 */
async function flush() {
  await act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  });
}

beforeEach(() => {
  // installMockWebSocket's cleanup runs vi.unstubAllGlobals(), which also drops
  // the fetch stub — re-apply it for every test.
  vi.stubGlobal('fetch', mockFetch);
  mockFetch.mockReset();
  mockFetch.mockResolvedValue(ticketOk());
  vi.mocked(navigate).mockReset();
  vi.mocked(clearToken).mockReset();
});

describe('openWebSocket', () => {
  let cleanup: () => void;
  beforeEach(() => { cleanup = installMockWebSocket(); });
  afterEach(() => cleanup());

  it('fetches a ticket from /auth/ws-ticket before opening the WebSocket', async () => {
    const ws = await openWebSocket(TEST_URL);
    expect(mockFetch).toHaveBeenCalledWith('/auth/ws-ticket', expect.objectContaining({ method: 'POST' }));
    // JWT travels in the Authorization header, never in the WS URL.
    const init = mockFetch.mock.calls[0][1] as RequestInit;
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer jwt-123');
    expect(ws.url).toBe(`${TEST_URL}?ticket=tkt-abc`);
    expect(ws.url).not.toContain('jwt-123');
  });

  it('clears auth and navigates to login on a 401 from the ticket endpoint', async () => {
    mockFetch.mockResolvedValue({ ok: false, status: 401, json: async () => ({}) });
    await expect(openWebSocket(TEST_URL)).rejects.toThrow('auth-expired');
    expect(clearToken).toHaveBeenCalledOnce();
    expect(navigate).toHaveBeenCalledWith('login');
  });
});

describe('initial connection', () => {
  let cleanup: () => void;

  beforeEach(() => {
    cleanup = installMockWebSocket();
  });
  afterEach(() => cleanup());

  it('status starts as "connecting"', () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    expect(result.current.status).toBe('connecting');
  });

  it('constructs a WebSocket carrying the ticket once the fetch resolves', async () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    expect(lastWs?.url).toBe(`${TEST_URL}?ticket=tkt-abc`);
  });

  it('status becomes "connected" when ws.onopen fires', async () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => lastWs!.simulateOpen());
    expect(result.current.status).toBe('connected');
  });
});

describe('message handling', () => {
  let cleanup: () => void;

  beforeEach(() => {
    cleanup = installMockWebSocket();
  });
  afterEach(() => cleanup());

  it('calls onMessage with parsed ServerMessage when ws.onmessage fires', async () => {
    const onMessage = vi.fn();
    renderHook(() => useWebSocket(TEST_URL, onMessage));
    await flush();
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateMessage(makeServerChatMessage());
    });
    expect(onMessage).toHaveBeenCalledOnce();
    expect(onMessage.mock.calls[0][0]).toMatchObject({ type: 'chat_message' });
  });

  it('does not throw when ws receives malformed JSON', async () => {
    const onMessage = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, onMessage));
    await flush();
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateMalformedMessage();
    });
    expect(onMessage).not.toHaveBeenCalled();
    expect(result.current.status).toBe('connected');
  });

  it('uses the latest onMessage callback after it changes', async () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(({ cb }) => useWebSocket(TEST_URL, cb), {
      initialProps: { cb: first },
    });
    await flush();
    act(() => lastWs!.simulateOpen());
    rerender({ cb: second });
    act(() => lastWs!.simulateMessage(makeServerChatMessage()));
    expect(second).toHaveBeenCalledOnce();
    expect(first).not.toHaveBeenCalled();
  });
});

describe('disconnection and reconnect', () => {
  let cleanup: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    cleanup = installMockWebSocket();
  });
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it('status becomes "disconnected" when ws.onclose fires', async () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    expect(result.current.status).toBe('disconnected');
  });

  it('reconnects by fetching a fresh ticket and opening a new WebSocket after RECONNECT_MS', async () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    const firstWs = lastWs;
    expect(mockFetch).toHaveBeenCalledTimes(1);
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    await act(async () => {
      vi.advanceTimersByTime(3001);
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    // A second ticket was fetched (not a bare reuse) and a new socket opened.
    expect(mockFetch).toHaveBeenCalledTimes(2);
    expect(lastWs).not.toBe(firstWs);
    expect(lastWs?.url).toBe(`${TEST_URL}?ticket=tkt-abc`);
  });

  it('stops reconnecting and routes to login when the ticket fetch returns 401', async () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    const firstWs = lastWs;
    // The token expires; the next ticket fetch (on reconnect) is rejected.
    mockFetch.mockResolvedValue({ ok: false, status: 401, json: async () => ({}) });
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    await act(async () => {
      vi.advanceTimersByTime(3001);
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    expect(navigate).toHaveBeenCalledWith('login');
    expect(clearToken).toHaveBeenCalled();
    // No new socket and no further reconnect scheduled.
    expect(lastWs).toBe(firstWs);
    await act(async () => {
      vi.advanceTimersByTime(3001);
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    expect(lastWs).toBe(firstWs);
  });

  it('does NOT reconnect if the hook is unmounted before the timer fires', async () => {
    const { unmount } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    const wsAfterClose = lastWs;
    unmount();
    await act(async () => {
      vi.advanceTimersByTime(3001);
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    expect(lastWs).toBe(wsAfterClose);
  });
});

describe('error handling', () => {
  let cleanup: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    cleanup = installMockWebSocket();
  });
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it('calls ws.close() when ws.onerror fires', async () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateError();
    });
    expect(lastWs!.close).toHaveBeenCalled();
  });
});

describe('send()', () => {
  let cleanup: () => void;

  beforeEach(() => {
    cleanup = installMockWebSocket();
  });
  afterEach(() => cleanup());

  it('calls ws.send with JSON-serialized message when readyState is OPEN', async () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => lastWs!.simulateOpen());
    act(() => result.current.send({ type: 'chat_message', conv_id: 'x', content: 'hi' }));
    expect(lastWs!.send).toHaveBeenCalledWith(
      JSON.stringify({ type: 'chat_message', conv_id: 'x', content: 'hi' })
    );
  });

  it('does nothing when readyState is not OPEN (still connecting)', async () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    // Don't simulate open — readyState stays CONNECTING
    act(() => result.current.send({ type: 'chat_message', conv_id: 'x', content: 'hi' }));
    expect(lastWs!.send).not.toHaveBeenCalled();
  });
});

describe('onOpen()', () => {
  let cleanup: () => void;

  beforeEach(() => {
    cleanup = installMockWebSocket();
  });
  afterEach(() => cleanup());

  it('registers a handler that fires when ws opens', async () => {
    const handler = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => result.current.onOpen(handler));
    act(() => lastWs!.simulateOpen());
    expect(handler).toHaveBeenCalledOnce();
  });

  it('immediately calls the handler if ws is already OPEN when onOpen is called', async () => {
    const handler = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => lastWs!.simulateOpen());
    act(() => result.current.onOpen(handler));
    expect(handler).toHaveBeenCalledOnce();
  });

  it('returns an unsubscribe function that removes the handler', async () => {
    const handler = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    let unsub!: () => void;
    act(() => { unsub = result.current.onOpen(handler); });
    act(() => unsub());
    act(() => lastWs!.simulateOpen());
    expect(handler).not.toHaveBeenCalled();
  });

  it('swallows errors thrown by an onOpen handler', async () => {
    const bad = vi.fn(() => { throw new Error('boom'); });
    const good = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => {
      result.current.onOpen(bad);
      result.current.onOpen(good);
    });
    expect(() => act(() => lastWs!.simulateOpen())).not.toThrow();
    expect(good).toHaveBeenCalledOnce();
  });

  it('multiple handlers all fire on open', async () => {
    const h1 = vi.fn();
    const h2 = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => {
      result.current.onOpen(h1);
      result.current.onOpen(h2);
    });
    act(() => lastWs!.simulateOpen());
    expect(h1).toHaveBeenCalledOnce();
    expect(h2).toHaveBeenCalledOnce();
  });

  it('onOpen is the same reference across re-renders', () => {
    const { result, rerender } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    const first = result.current.onOpen;
    rerender();
    expect(result.current.onOpen).toBe(first);
  });

  it('send is the same reference across re-renders', () => {
    const { result, rerender } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    const first = result.current.send;
    rerender();
    expect(result.current.send).toBe(first);
  });
});

describe('unmount cleanup', () => {
  let cleanup: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    cleanup = installMockWebSocket();
  });
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it('calls ws.close() on unmount', async () => {
    const { unmount } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => lastWs!.simulateOpen());
    const ws = lastWs!;
    unmount();
    expect(ws.close).toHaveBeenCalled();
  });

  it('clears the reconnect timeout on unmount', async () => {
    const { unmount } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    await flush();
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    const wsBeforeUnmount = lastWs;
    unmount();
    await act(async () => {
      vi.advanceTimersByTime(3001);
      for (let i = 0; i < 5; i += 1) await Promise.resolve();
    });
    // No new WebSocket should have been constructed after unmount
    expect(lastWs).toBe(wsBeforeUnmount);
  });
});
