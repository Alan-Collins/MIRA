import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useWebSocket } from './useWebSocket';
import { MockWebSocket, installMockWebSocket, lastWs } from '../test/wsTestUtils';
import { makeServerChatMessage } from '../test/fixtures';

const TEST_URL = 'ws://localhost:8765/ws';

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

  it('constructs a WebSocket with the given URL', () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    expect(lastWs?.url).toBe(TEST_URL);
  });

  it('status becomes "connected" when ws.onopen fires', () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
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

  it('calls onMessage with parsed ServerMessage when ws.onmessage fires', () => {
    const onMessage = vi.fn();
    renderHook(() => useWebSocket(TEST_URL, onMessage));
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateMessage(makeServerChatMessage());
    });
    expect(onMessage).toHaveBeenCalledOnce();
    expect(onMessage.mock.calls[0][0]).toMatchObject({ type: 'chat_message' });
  });

  it('does not throw when ws receives malformed JSON', () => {
    const onMessage = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, onMessage));
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateMalformedMessage();
    });
    expect(onMessage).not.toHaveBeenCalled();
    expect(result.current.status).toBe('connected');
  });

  it('uses the latest onMessage callback after it changes', () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(({ cb }) => useWebSocket(TEST_URL, cb), {
      initialProps: { cb: first },
    });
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

  it('status becomes "disconnected" when ws.onclose fires', () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    expect(result.current.status).toBe('disconnected');
  });

  it('reconnects by constructing a new WebSocket after RECONNECT_MS', () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    const firstWs = lastWs;
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    act(() => vi.advanceTimersByTime(3001));
    expect(lastWs).not.toBe(firstWs);
    expect(lastWs?.url).toBe(TEST_URL);
  });

  it('does NOT reconnect if the hook is unmounted before the timer fires', () => {
    const { unmount } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    const wsAfterClose = lastWs;
    unmount();
    act(() => vi.advanceTimersByTime(3001));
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

  it('calls ws.close() when ws.onerror fires', () => {
    renderHook(() => useWebSocket(TEST_URL, vi.fn()));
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

  it('calls ws.send with JSON-serialized message when readyState is OPEN', () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => lastWs!.simulateOpen());
    act(() => result.current.send({ type: 'chat_message', conv_id: 'x', content: 'hi' }));
    expect(lastWs!.send).toHaveBeenCalledWith(
      JSON.stringify({ type: 'chat_message', conv_id: 'x', content: 'hi' })
    );
  });

  it('does nothing when readyState is not OPEN (still connecting)', () => {
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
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

  it('registers a handler that fires when ws opens', () => {
    const handler = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => result.current.onOpen(handler));
    act(() => lastWs!.simulateOpen());
    expect(handler).toHaveBeenCalledOnce();
  });

  it('immediately calls the handler if ws is already OPEN when onOpen is called', () => {
    const handler = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => lastWs!.simulateOpen());
    act(() => result.current.onOpen(handler));
    expect(handler).toHaveBeenCalledOnce();
  });

  it('returns an unsubscribe function that removes the handler', () => {
    const handler = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    let unsub!: () => void;
    act(() => { unsub = result.current.onOpen(handler); });
    act(() => unsub());
    act(() => lastWs!.simulateOpen());
    expect(handler).not.toHaveBeenCalled();
  });

  it('swallows errors thrown by an onOpen handler', () => {
    const bad = vi.fn(() => { throw new Error('boom'); });
    const good = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => {
      result.current.onOpen(bad);
      result.current.onOpen(good);
    });
    expect(() => act(() => lastWs!.simulateOpen())).not.toThrow();
    expect(good).toHaveBeenCalledOnce();
  });

  it('multiple handlers all fire on open', () => {
    const h1 = vi.fn();
    const h2 = vi.fn();
    const { result } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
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

  it('calls ws.close() on unmount', () => {
    const { unmount } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => lastWs!.simulateOpen());
    const ws = lastWs!;
    unmount();
    expect(ws.close).toHaveBeenCalled();
  });

  it('clears the reconnect timeout on unmount', () => {
    const { unmount } = renderHook(() => useWebSocket(TEST_URL, vi.fn()));
    act(() => {
      lastWs!.simulateOpen();
      lastWs!.simulateClose();
    });
    const wsBeforeUnmount = lastWs;
    unmount();
    act(() => vi.advanceTimersByTime(3001));
    // No new WebSocket should have been constructed after unmount
    expect(lastWs).toBe(wsBeforeUnmount);
  });
});
