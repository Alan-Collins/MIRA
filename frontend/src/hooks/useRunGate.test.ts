import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { useRunGate, RUN_BACKSTOP_MS } from './useRunGate';

describe('useRunGate', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('starts idle', () => {
    const { result } = renderHook(() => useRunGate());
    expect(result.current.runInFlight).toBe(false);
  });

  it('blocks a second run until the first one reports back', () => {
    // The whole point: a double-click used to put two run frames on the wire
    // within the server's floor, and the second came back as a throttle notice.
    const { result } = renderHook(() => useRunGate());

    act(() => { result.current.noteRunStarted(); });
    expect(result.current.runInFlight).toBe(true);

    act(() => { result.current.noteRunFinished(); });
    expect(result.current.runInFlight).toBe(false);
  });

  it('releases the gate on its own if nothing ever reports back', () => {
    // A run whose completion signal is lost (a dropped frame, an error path
    // that broadcasts nothing) must not leave the button dead for the session.
    const { result } = renderHook(() => useRunGate());
    act(() => { result.current.noteRunStarted(); });

    act(() => { vi.advanceTimersByTime(RUN_BACKSTOP_MS + 1); });
    expect(result.current.runInFlight).toBe(false);
  });

  it('does not release early when a later run restarts the clock', () => {
    const { result } = renderHook(() => useRunGate());
    act(() => { result.current.noteRunStarted(); });
    act(() => { vi.advanceTimersByTime(RUN_BACKSTOP_MS - 100); });
    act(() => { result.current.noteRunFinished(); });
    act(() => { result.current.noteRunStarted(); });

    // The first run's backstop must not fire against the second run.
    act(() => { vi.advanceTimersByTime(200); });
    expect(result.current.runInFlight).toBe(true);
  });

  it('finishing when no run is in flight is harmless', () => {
    const { result } = renderHook(() => useRunGate());
    act(() => { result.current.noteRunFinished(); });
    expect(result.current.runInFlight).toBe(false);
  });
});
