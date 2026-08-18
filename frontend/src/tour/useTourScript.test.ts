import { StrictMode } from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import type { TerminalLine } from '../lib/protocol';
import { useTourScript, type ScriptEvent, type TourScriptSinks } from './useTourScript';

/** Build a fresh set of mock state sinks; setTermLines applies the updater against
 *  a live array so terminal accumulation can be asserted end-to-end. `reset` clears it. */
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
    reset: vi.fn(() => {
      term.length = 0;
    }),
    onDone: vi.fn(),
    term,
    ...overrides,
  };
  return sinks;
}

/** A three-beat conversation: peer greeting → user reply → peer follow-up. */
function convo(): ScriptEvent[] {
  return [
    { kind: 'peer-stream', sender: 'Ada', text: 'one two three four five six' },
    { kind: 'pause', ms: 3000 },
    { kind: 'user-message', text: 'How should I handle N?' },
    { kind: 'pause', ms: 3000 },
    { kind: 'peer-stream', sender: 'Ada', text: 'seven eight nine' },
  ];
}

describe('useTourScript — stepped playback', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('applies the first beat on mount and then holds paused (start after the first turn)', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() => useTourScript(convo(), sinks));

    // The greeting (beat 0) is fully applied on mount…
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five six');
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
    // …but nothing past it, and the player is paused at the first turn.
    expect(sinks.appendUser).not.toHaveBeenCalled();
    expect(result.current.playing).toBe(false);
    expect(result.current.done).toBe(false);
    expect(result.current.atStart).toBe(true);

    // Time passing while paused changes nothing.
    act(() => { vi.advanceTimersByTime(20000); });
    expect(sinks.appendUser).not.toHaveBeenCalled();
  });

  it('autoPlay begins streaming from the first beat on mount, without any play() call', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() => useTourScript(convo(), sinks, { autoPlay: true }));

    // The gate opened on mount: the first beat is applied and playback is already running.
    expect(result.current.playing).toBe(true);
    expect(sinks.appendUser).not.toHaveBeenCalled();

    // Left to run, it streams the remaining beats to completion and fires onDone once.
    act(() => { vi.runAllTimers(); });
    expect(sinks.appendUser).toHaveBeenCalledWith('How should I handle N?');
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five sixseven eight nine');
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
  });

  it('autoPlay waits for the start gate before streaming', () => {
    const sinks = makeSinks();
    const events = convo();
    const { result, rerender } = renderHook(
      ({ start }) => useTourScript(events, sinks, { start, autoPlay: true }),
      { initialProps: { start: false } },
    );

    // Gated off: nothing runs and playback has not begun.
    act(() => { vi.advanceTimersByTime(20000); });
    expect(sinks.appendPeerDelta).not.toHaveBeenCalled();
    expect(result.current.playing).toBe(false);

    // Opening the gate applies the first beat and auto-streams onward.
    rerender({ start: true });
    expect(result.current.playing).toBe(true);
    act(() => { vi.runAllTimers(); });
    expect(sinks.appendUser).toHaveBeenCalledWith('How should I handle N?');
    expect(result.current.done).toBe(true);
  });

  it('play() auto-streams the remaining beats to completion, firing onDone once', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() => useTourScript(convo(), sinks));

    act(() => { result.current.play(); });
    expect(result.current.playing).toBe(true);

    act(() => { vi.runAllTimers(); });
    expect(sinks.appendUser).toHaveBeenCalledWith('How should I handle N?');
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five sixseven eight nine');
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(2);
    expect(result.current.done).toBe(true);
    expect(result.current.atEnd).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
  });

  it('stepForward() applies the next whole beat instantly with no timers pending', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() => useTourScript(convo(), sinks));

    act(() => { result.current.stepForward(); });
    expect(vi.getTimerCount()).toBe(0);
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);
    expect(sinks.appendUser).toHaveBeenCalledWith('How should I handle N?');
    expect(result.current.atStart).toBe(false);
    expect(result.current.done).toBe(false);

    // Stepping onto the final beat finishes the playback exactly once.
    act(() => { result.current.stepForward(); });
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
  });

  it('stepBackward() rebuilds from a reset up to the previous beat, never before the first turn', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() => useTourScript(convo(), sinks));

    act(() => { result.current.stepForward(); }); // now showing the user turn
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);

    act(() => { result.current.stepBackward(); });
    // The transcript is rebuilt: reset fires, and the user turn is no longer present.
    expect(sinks.reset).toHaveBeenCalledTimes(1);
    expect(sinks.appendUser).toHaveBeenCalledTimes(1); // not re-applied — only beat 0 replayed
    expect(result.current.atStart).toBe(true);

    // Already at the first turn: stepping back again is a no-op (no extra reset).
    act(() => { result.current.stepBackward(); });
    expect(sinks.reset).toHaveBeenCalledTimes(1);
  });

  it('pause() freezes an auto-play and play() resumes from the same point', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() => useTourScript(convo(), sinks));

    act(() => { result.current.play(); });
    act(() => { vi.advanceTimersByTime(120); }); // a couple of chunks into beat 0 already applied on mount; drive the user beat
    act(() => { result.current.pause(); });
    expect(result.current.playing).toBe(false);
    const frozen = vi.mocked(sinks.appendPeerDelta).mock.calls.length;

    act(() => { vi.advanceTimersByTime(20000); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(frozen);

    act(() => { result.current.play(); });
    act(() => { vi.runAllTimers(); });
    expect(result.current.done).toBe(true);
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(2);
  });

  it('skipToEnd() synchronously yields the full transcript, terminal, and code and fires onDone once', () => {
    const sinks = makeSinks();
    const code = 'def compare(a, b):\n    count = 0\n    return count';
    const events: ScriptEvent[] = [
      { kind: 'peer-stream', sender: 'Ada', text: 'go ahead' },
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

    expect(vi.getTimerCount()).toBe(0);
    expect(result.current.done).toBe(true);
    expect(result.current.playing).toBe(false);

    expect(sinks.setCode).toHaveBeenLastCalledWith(code);
    expect(sinks.term).toEqual([
      { stream: 'stdout', text: 'Mismatches: 2' },
      { stream: 'stdout', text: 'Done' },
    ]);
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('go aheadlooks right so far');
    expect(sinks.appendUser).toHaveBeenCalledWith('running it');

    act(() => { vi.runAllTimers(); });
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
  });

  it('applies the first beat exactly once even when StrictMode double-invokes effects', () => {
    // Regression: the mount-init effect must be idempotent under StrictMode's
    // mount → unmount → remount probe, or the first turn duplicates.
    const sinks = makeSinks();
    const events: ScriptEvent[] = [
      { kind: 'peer-stream', sender: 'Ada', text: 'one two three' },
      { kind: 'pause', ms: 1000 },
      { kind: 'user-message', text: 'hi' },
    ];
    renderHook(() => useTourScript(events, sinks), { wrapper: StrictMode });

    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three');
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
  });

  it('peer-message lands the complete reply in a single tick after its leading pause', () => {
    const sinks = makeSinks();
    const answer = 'A long complete answer with many many words that must not be chunked.';
    const events: ScriptEvent[] = [
      { kind: 'user-message', text: 'Explain this task.' },
      { kind: 'pause', ms: 1500 },
      { kind: 'peer-message', sender: 'Assistant', text: answer },
    ];
    const { result } = renderHook(() => useTourScript(events, sinks));

    // Beat 0: only the user's question is up.
    expect(sinks.appendUser).toHaveBeenCalledWith('Explain this task.');
    expect(sinks.appendPeerDelta).not.toHaveBeenCalled();

    act(() => { result.current.play(); });
    // During the "thinking" pause nothing streams…
    act(() => { vi.advanceTimersByTime(1499); });
    expect(sinks.appendPeerDelta).not.toHaveBeenCalled();

    // …then the whole reply lands at once: one delta with the full text, one end.
    // (Two advances: the pause tick fires first, then its chained zero-delay dump tick.)
    act(() => { vi.advanceTimersByTime(1); });
    act(() => { vi.advanceTimersByTime(1); });
    expect(sinks.appendPeerDelta).toHaveBeenCalledTimes(1);
    expect(sinks.appendPeerDelta).toHaveBeenCalledWith('Assistant', answer);
    expect(sinks.endPeerStream).toHaveBeenCalledTimes(1);
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
  });

  it('holds everything until the start gate opens', () => {
    const sinks = makeSinks();
    const events = convo();
    const { rerender } = renderHook(({ start }) => useTourScript(events, sinks, { start }), {
      initialProps: { start: false },
    });

    // Gated off: not even the first beat runs.
    act(() => { vi.advanceTimersByTime(20000); });
    expect(sinks.appendPeerDelta).not.toHaveBeenCalled();

    // Opening the gate applies the first beat.
    rerender({ start: true });
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five six');
  });
});

describe('useTourScript — rewind on runId', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('replays from the first beat when runId changes mid-script', () => {
    const sinks = makeSinks();
    const events = convo();
    const { result, rerender } = renderHook(
      ({ runId }) => useTourScript(events, sinks, { runId }),
      { initialProps: { runId: 0 } },
    );
    act(() => result.current.stepForward()); // onto beat 1
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);
    expect(result.current.atStart).toBe(false);

    rerender({ runId: 1 });
    expect(sinks.reset).toHaveBeenCalled();
    expect(result.current.atStart).toBe(true);
    expect(result.current.done).toBe(false);
    // Beat 0 is back on screen (streamed a second time), and nothing past it.
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five six'.repeat(2));
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);
  });

  // The hazard the tour's step-Back has to survive: a finished script fires onDone
  // exactly once per run, so without a rewind, stepping back onto a playback step
  // would strand the tour with a completed player that can never advance again.
  it('makes a finished script playable (and completable) again', () => {
    const sinks = makeSinks();
    const events = convo();
    const { result, rerender } = renderHook(
      ({ runId }) => useTourScript(events, sinks, { runId }),
      { initialProps: { runId: 0 } },
    );
    act(() => result.current.skipToEnd());
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(1);

    rerender({ runId: 1 });
    expect(result.current.done).toBe(false);
    expect(result.current.atStart).toBe(true);

    act(() => result.current.skipToEnd());
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(2);
  });

  it('rewinds to pristine (no beats applied) while the start gate is shut', () => {
    const sinks = makeSinks();
    const events = convo();
    const { result, rerender } = renderHook(
      ({ runId, start }) => useTourScript(events, sinks, { runId, start }),
      { initialProps: { runId: 0, start: true } },
    );
    act(() => result.current.skipToEnd());
    vi.mocked(sinks.appendPeerDelta).mockClear();

    // Stepping back off the playback step shuts the gate and bumps the run.
    rerender({ runId: 1, start: false });
    expect(sinks.reset).toHaveBeenCalled();
    expect(sinks.appendPeerDelta).not.toHaveBeenCalled();

    // Re-entering the step opens the gate again and starts from beat 0.
    rerender({ runId: 1, start: true });
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five six');
  });

  it('replays with auto-play when the script had it', () => {
    const sinks = makeSinks();
    const events = convo();
    const { result, rerender } = renderHook(
      ({ runId }) => useTourScript(events, sinks, { runId, autoPlay: true }),
      { initialProps: { runId: 0 } },
    );
    act(() => result.current.skipToEnd());

    rerender({ runId: 1 });
    expect(result.current.playing).toBe(true);
    act(() => { vi.advanceTimersByTime(20000); });
    expect(result.current.done).toBe(true);
  });
});

describe('useTourScript — settled (a scene the tour has already played)', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  // A view remounted on a step *after* its playback (the tour's "leave the session"
  // step, reached by stepping back) must show the conversation as the visitor left
  // it — complete — without re-running the hand-off that moved the tour on.
  it('applies the whole script at once and never fires onDone', () => {
    const sinks = makeSinks();
    const { result } = renderHook(() =>
      useTourScript(convo(), sinks, { start: false, settled: true }),
    );
    const streamed = vi.mocked(sinks.appendPeerDelta).mock.calls.map((c) => c[1]).join('');
    expect(streamed).toBe('one two three four five sixseven eight nine');
    expect(sinks.appendUser).toHaveBeenCalledTimes(1);
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).not.toHaveBeenCalled();
  });

  it('restores the finished scene on a rewind rather than emptying it', () => {
    const sinks = makeSinks();
    const events = convo();
    const { result, rerender } = renderHook(
      ({ runId, settled }) => useTourScript(events, sinks, { start: !settled, settled, runId }),
      { initialProps: { runId: 0, settled: false } },
    );
    act(() => result.current.skipToEnd());
    expect(sinks.onDone).toHaveBeenCalledTimes(1);
    vi.mocked(sinks.appendUser).mockClear();

    // Stepping back onto a step that shows the same view, past its playback.
    rerender({ runId: 1, settled: true });
    expect(sinks.reset).toHaveBeenCalled();
    expect(sinks.appendUser).toHaveBeenCalledTimes(1); // rebuilt, not left empty
    expect(result.current.done).toBe(true);
    expect(sinks.onDone).toHaveBeenCalledTimes(1); // and no second hand-off
  });
});
