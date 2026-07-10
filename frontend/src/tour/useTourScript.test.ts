import { StrictMode } from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import type { TerminalLine } from '../lib/protocol';
import { useTourScript, type ScriptEvent, type TourScriptSinks } from './useTourScript';

/** Build a fresh set of mock state sinks; setTermLines applies the updater against
 *  a live array so terminal accumulation can be asserted end-to-end. */
function makeSinks(overrides: Partial<TourScriptSinks> = {}) {
  const term: TerminalLine[] = [];
  const sinks: TourScriptSinks & { term: TerminalLine[] } = {
    appendUser: vi.fn(),
    appendPeerDelta: vi.fn(),
    endPeerStream: vi.fn(),
    appendSystem: vi.fn(),
    setCode: vi.fn(),
    setTermLines: vi.fn((updater: (prev: TerminalLine[]) => TerminalLine[]) => {
      const next = updater([...term]);
      term.length = 0;
      term.push(...next);
    }),
    onDone: vi.fn(),
    term,
    ...overrides,
  };
  return sinks;
}

describe('useTourScript', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('emits a user message, then a typing gap, then streamed deltas ending with endPeerStream', () => {
    const sinks = makeSinks();
    // 14 words -> 5 chunks of up to 3 words each.
    const peerText = 'I tried it on a sequence with an unknown base and got something unexpected.';
    const events: ScriptEvent[] = [
      { kind: 'user-message', text: 'How should I handle N?' },
      { kind: 'pause', ms: 3000 },
      { kind: 'peer-stream', sender: 'Ada', text: peerText },
    ];
    renderHook(() => useTourScript(events, sinks));

    // The user message posts immediately (delay 0).
    act(() => { vi.advanceTimersByTime(1); });
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);
    expect(sinks.appendUser).toHaveBeenCalledWith('How should I handle N?');

    // Typing gap: partway through the pause, no peer deltas yet.
    act(() => { vi.advanceTimersByTime(2000); });
    expect(sinks.appendPeerDelta).not.toHaveBeenCalled();

    // First chunk lands ~60ms after the 3000ms pause completes.
    act(() => { vi.advanceTimersByTime(1000 + 60); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(1);
    expect(vi.mocked(sinks.appendPeerDelta).mock.calls[0][0]).toBe('Ada');
    expect(sinks.endPeerStream).not.toHaveBeenCalled();

    // The bubble grows one chunk at a time (intermediate state, not just final).
    act(() => { vi.advanceTimersByTime(60); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(2);
    expect(sinks.endPeerStream).not.toHaveBeenCalled();

    // Drain the rest: all chunks applied, stream closed exactly once.
    act(() => { vi.runAllTimers(); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(5);
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
    // Deltas concatenate to the original reply verbatim.
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe(peerText);
  });

  it('applies a system event with the exact tool-notice copy', () => {
    const sinks = makeSinks();
    const copy = 'using run_hidden_tests to privately check your current code against the exercise’s hidden tests';
    renderHook(() => useTourScript([{ kind: 'system', text: copy }], sinks));

    act(() => { vi.runAllTimers(); });
    expect(sinks.appendSystem).toHaveBeenCalledTimes(1);
    expect(sinks.appendSystem).toHaveBeenCalledWith(copy);
  });

  it('pause() freezes progress and resume() continues from the same cursor', () => {
    const sinks = makeSinks();
    const events: ScriptEvent[] = [
      { kind: 'user-message', text: 'hi' },
      { kind: 'peer-stream', sender: 'Ada', text: 'one two three four five six' },
    ];
    const { result } = renderHook(() => useTourScript(events, sinks));

    // Post the user message and the first peer chunk.
    act(() => { vi.advanceTimersByTime(60); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(1);

    act(() => { result.current.pause(); });
    expect(result.current.playing).toBe(false);
    const frozen = vi.mocked(sinks.appendPeerDelta).mock.calls.length;

    // Time passes while paused: nothing further applies.
    act(() => { vi.advanceTimersByTime(10000); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(frozen);
    expect(sinks.endPeerStream).not.toHaveBeenCalled();

    // Resume picks up from the same tick.
    act(() => { result.current.resume(); });
    expect(result.current.playing).toBe(true);
    act(() => { vi.runAllTimers(); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(2);
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
    expect(result.current.done).toBe(true);
  });

  it('skipToEnd() synchronously yields the full transcript, terminal, and code and fires onDone once', () => {
    const sinks = makeSinks();
    const code = 'def compare(a, b):\n    count = 0\n    return count';
    const events: ScriptEvent[] = [
      { kind: 'set-code', code },
      { kind: 'user-message', text: 'running it' },
      { kind: 'terminal', lines: [
        { stream: 'stdout', text: 'Mismatches: 2' },
        { stream: 'stdout', text: 'Done' },
      ] },
      { kind: 'peer-stream', sender: 'Ada', text: 'looks right so far' },
    ];
    const { result } = renderHook(() => useTourScript(events, sinks));

    act(() => { result.current.skipToEnd(); });

    // No timers pending after a synchronous skip.
    expect(vi.getTimerCount()).toBe(0);
    expect(result.current.done).toBe(true);
    expect(result.current.playing).toBe(false);

    // Final code is the whole snippet; terminal holds both lines in order.
    expect(sinks.setCode).toHaveBeenLastCalledWith(code);
    expect(sinks.term).toEqual([
      { stream: 'stdout', text: 'Mismatches: 2' },
      { stream: 'stdout', text: 'Done' },
    ]);

    // Full peer reply and stream close applied.
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('looks right so far');
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
    expect(sinks.appendUser).toHaveBeenCalledWith('running it');

    // onDone fires exactly once, even if timers are drained afterward.
    act(() => { vi.runAllTimers(); });
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
  });

  it('starts playback on mount even when StrictMode double-invokes effects', () => {
    // Regression: the mentor tour view starts with the default `start: true`, so its
    // playback kicks off on mount. Under StrictMode's mount → unmount → remount effect
    // probe, the simulated unmount tore down the first scheduled timer while the remount
    // skipped rescheduling — leaving `playing` true but nothing queued, so the demo hung
    // until a manual pause/resume re-armed the cursor.
    const sinks = makeSinks();
    const events: ScriptEvent[] = [
      { kind: 'user-message', text: 'hi' },
      { kind: 'peer-stream', sender: 'Ada', text: 'one two three' },
    ];
    const { result } = renderHook(() => useTourScript(events, sinks), { wrapper: StrictMode });

    // The user message must post from the mount-scheduled timer, with no manual resume.
    act(() => { vi.advanceTimersByTime(1); });
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);

    act(() => { vi.runAllTimers(); });
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
    expect(result.current.done).toBe(true);
    // Each streamed word applies exactly once — the double-invoke must not duplicate ticks.
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three');
  });

  it('clears pending timers on unmount without further mutator calls', () => {
    const sinks = makeSinks();
    const events: ScriptEvent[] = [
      { kind: 'user-message', text: 'hi' },
      { kind: 'pause', ms: 1000 },
      { kind: 'peer-stream', sender: 'Ada', text: 'one two three four five six' },
    ];
    const { unmount } = renderHook(() => useTourScript(events, sinks));

    act(() => { vi.advanceTimersByTime(1); });
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);
    const before = vi.mocked(sinks.appendPeerDelta).mock.calls.length;

    unmount();
    expect(vi.getTimerCount()).toBe(0);

    act(() => { vi.runAllTimers(); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(before);
    expect(sinks.onDone).not.toHaveBeenCalled();
  });
});
