import { useEffect, useRef, useState } from 'react';
import type { TerminalLine } from '../lib/protocol';

/**
 * Playback engine shared by both animated tour conversations (`TourPairCodingView`,
 * `TourMentorView`). A timeline of {@link ScriptEvent}s is compiled once on mount into a flat
 * array of atomic ticks, grouped into **beats** (one content event + its leading pause), then
 * replayed over the caller's state sinks via a chained-`setTimeout` cursor. See
 * `.scratch/guided_tour/design.md` §5–§6.
 *
 * Playback is *stepped*: the first beat is applied once the gate opens, then the player either
 * holds paused (the default) or — when `autoPlay` is set — streams straight on from that first
 * beat. Either way the visitor keeps full control via the transport: play (stream on), pause, step
 * forward/back one beat, or skip to the end. Stepping back rebuilds state from scratch (a `reset`
 * sink clears the chat/editor/terminal) and instantly replays the beats up to the target, which
 * keeps the beat cursor the single source of truth.
 */
export type ScriptEvent =
  | { kind: 'user-message'; text: string }
  | { kind: 'peer-stream'; sender: string; text: string } // token-streamed reply
  | { kind: 'peer-message'; sender: string; text: string } // complete reply landing at once
  | { kind: 'system'; text: string } // tool-use pill (verbatim TOOL_NOTICES copy)
  | { kind: 'set-code'; code: string } // editor stage
  | { kind: 'terminal'; lines: TerminalLine[] } // stdout/stderr lines
  | { kind: 'pause'; ms: number }; // beat between turns (~3000)

/**
 * The state mutators the player drives. The chat mutators come straight from `useChatHistory`;
 * `setCode`/`setTermLines` are supplied only by the exercise view. `reset` returns every sink to
 * its pristine state (empty transcript, starter code, empty terminal) so a step-back can rebuild
 * from beat 0. Kept view-agnostic so both session views reuse the same hook.
 */
export interface TourScriptSinks {
  appendUser: (text: string) => void;
  appendPeerDelta: (sender: string, delta: string) => void;
  endPeerStream: (ts?: string | null) => void;
  appendSystem: (text: string) => void;
  setCode?: (code: string) => void;
  setTermLines?: (updater: (prev: TerminalLine[]) => TerminalLine[]) => void;
  /** Clear the transcript (and editor/terminal, if present) so beats can be replayed from scratch. */
  reset: () => void;
  /** Fired once when the timeline completes (naturally, via skip, or by stepping onto the end). */
  onDone?: () => void;
}

export interface TourScriptController {
  playing: boolean;
  done: boolean;
  /** At the first turn — the back control is disabled (the first turn always stays shown). */
  atStart: boolean;
  /** The final beat has been reached (equivalent to `done`). */
  atEnd: boolean;
  /** Resume continuous, animated playback from the current position. */
  play: () => void;
  /** Freeze playback where it is. */
  pause: () => void;
  /** Apply the next whole beat instantly (completing any partially-streamed one first). */
  stepForward: () => void;
  /** Rebuild the transcript up to the previous beat boundary (never before the first turn). */
  stepBackward: () => void;
  /** Apply everything remaining synchronously and finish. */
  skipToEnd: () => void;
}

interface Tick {
  /** Delay (ms) to wait before applying this tick, measured from the previous one. */
  delay: number;
  apply: () => void;
}

// Pacing constants — realistic without being slow enough to bog down fake-timer tests.
const CHUNK_MS = 60; // per streamed word-chunk
const CODE_LINE_MS = 120; // per line typed into the editor
const TERM_LINE_MS = 150; // per line printed to the terminal
const SYSTEM_MS = 400; // before a tool-use pill appears

/** Split a reply into 3-word chunks (within the design's 2–4 range), preserving spacing so the
 *  concatenated deltas reproduce the original text verbatim. */
function chunkText(text: string, size = 3): string[] {
  const words = text.split(' ');
  const chunks: string[] = [];
  for (let i = 0; i < words.length; i += size) {
    const piece = words.slice(i, i + size).join(' ');
    chunks.push(i === 0 ? piece : ' ' + piece);
  }
  return chunks;
}

/** The ticks for a single content (non-pause) event. */
function contentTicks(ev: Exclude<ScriptEvent, { kind: 'pause' }>, sinksRef: { current: TourScriptSinks }): Tick[] {
  const ticks: Tick[] = [];
  switch (ev.kind) {
    case 'user-message':
      ticks.push({ delay: 0, apply: () => sinksRef.current.appendUser(ev.text) });
      break;
    case 'peer-stream': {
      for (const chunk of chunkText(ev.text)) {
        ticks.push({ delay: CHUNK_MS, apply: () => sinksRef.current.appendPeerDelta(ev.sender, chunk) });
      }
      ticks.push({ delay: CHUNK_MS, apply: () => sinksRef.current.endPeerStream() });
      break;
    }
    case 'peer-message':
      // The whole reply in one tick — the Why-MIRA chatbot's "instant dump".
      ticks.push({
        delay: 0,
        apply: () => {
          sinksRef.current.appendPeerDelta(ev.sender, ev.text);
          sinksRef.current.endPeerStream();
        },
      });
      break;
    case 'system':
      ticks.push({ delay: SYSTEM_MS, apply: () => sinksRef.current.appendSystem(ev.text) });
      break;
    case 'set-code': {
      const lines = ev.code.split('\n');
      for (let i = 0; i < lines.length; i++) {
        const prefix = lines.slice(0, i + 1).join('\n');
        ticks.push({ delay: CODE_LINE_MS, apply: () => sinksRef.current.setCode?.(prefix) });
      }
      break;
    }
    case 'terminal': {
      for (const line of ev.lines) {
        ticks.push({
          delay: TERM_LINE_MS,
          apply: () => sinksRef.current.setTermLines?.((prev) => [...prev, line]),
        });
      }
      break;
    }
  }
  return ticks;
}

/**
 * Compile events into a flat tick array plus `beatStarts`, the tick index at which each beat
 * begins (with a trailing sentinel = ticks.length). A beat is one content event together with the
 * pause that immediately precedes it; a trailing content-less pause (e.g. the final hold) folds
 * into the last beat rather than becoming a steppable no-op.
 */
function compile(events: ScriptEvent[], sinksRef: { current: TourScriptSinks }): { ticks: Tick[]; beatStarts: number[] } {
  const beats: Tick[][] = [];
  let cur: Tick[] = [];
  let curHasContent = false;
  const flush = () => {
    if (cur.length) beats.push(cur);
    cur = [];
    curHasContent = false;
  };
  for (const ev of events) {
    if (ev.kind === 'pause') {
      // A pause leads the *next* beat, so close the current one if it already has content.
      if (curHasContent) flush();
      cur.push({ delay: ev.ms, apply: () => {} });
      continue;
    }
    cur.push(...contentTicks(ev, sinksRef));
    curHasContent = true;
  }
  if (cur.length) {
    if (!curHasContent && beats.length) beats[beats.length - 1].push(...cur);
    else beats.push(cur);
  }

  const ticks: Tick[] = [];
  const beatStarts: number[] = [];
  for (const b of beats) {
    beatStarts.push(ticks.length);
    ticks.push(...b);
  }
  beatStarts.push(ticks.length);
  return { ticks, beatStarts };
}

export interface UseTourScriptOptions {
  /**
   * Gate that holds playback until the tour is ready for it. Defaults to `true` (init on mount).
   * The pair-coding view keeps this `false` while its intro modals highlight the interface, then
   * flips it `true` on the playback step so the scripted first turn never appears behind the
   * still-open modals.
   */
  start?: boolean;
  /**
   * Bumped by the tour's Back control. A change rewinds this player to a pristine run — timers
   * cleared, sinks reset, `done`/`onDone` re-armed — and, if the gate is open, applies the first
   * beat again (auto-playing on from there when `autoPlay` is set). Without it a script that has
   * already finished can never fire `onDone` a second time, so stepping back onto a playback step
   * would strand the tour on a completed player with no way forward.
   */
  runId?: number;
  /**
   * Mount (or rewind to) the finished scene: every beat applied at once, `done` set, and `onDone`
   * deliberately *not* fired. Set by a view rendering on a tour step that comes after its own
   * playback step — reachable by stepping back — where the visitor should meet the conversation as
   * they left it, complete, without the completion handing the tour forward a second time.
   */
  settled?: boolean;
  /**
   * When `true`, begin animated playback automatically as soon as the gate opens (right after the
   * first beat is applied) rather than holding paused. The visitor can still pause and step. Both
   * tour conversation views set this so the transcript plays on arrival — user testing found the
   * paused-on-open state unintuitive. Defaults to `false`.
   */
  autoPlay?: boolean;
}

export function useTourScript(
  events: ScriptEvent[],
  sinks: TourScriptSinks,
  options: UseTourScriptOptions = {},
): TourScriptController {
  const start = options.start ?? true;
  const autoPlay = options.autoPlay ?? false;
  const settled = options.settled ?? false;

  // Keep the latest sinks reachable from tick closures (which fire from effects/handlers, never
  // render) without recompiling the timeline.
  const sinksRef = useRef(sinks);
  useEffect(() => {
    sinksRef.current = sinks;
  });

  // Compile exactly once — the script is a stable constant for a given view. Held in lazy state
  // (not a ref) so the derived timeline is a render-safe value.
  const [{ ticks, beatStarts }] = useState(() => compile(events, sinksRef));
  const firstBoundary = beatStarts.length > 1 ? beatStarts[1] : ticks.length;

  const cursorRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const doneFiredRef = useRef(false);
  // The gate and the settled flag are read from refs by the mount/rewind effects, so that changing
  // either mid-run never re-triggers them: reopening the gate is the `start` effect's own job.
  const settledRef = useRef(settled);
  settledRef.current = settled;

  const [cursor, setCursorState] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [done, setDone] = useState(ticks.length === 0);

  const setCursor = (v: number) => {
    cursorRef.current = v;
    setCursorState(v);
  };

  const clearPending = () => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  // The next / previous beat boundary strictly after / before a cursor position.
  const nextBoundary = (c: number) => {
    for (const b of beatStarts) if (b > c) return b;
    return ticks.length;
  };
  const prevBoundary = (c: number) => {
    let p = 0;
    for (const b of beatStarts) {
      if (b < c) p = b;
      else break;
    }
    return p;
  };

  const applyRange = (from: number, to: number) => {
    for (let i = from; i < to; i++) ticks[i].apply();
  };

  const finish = () => {
    clearPending();
    setPlaying(false);
    setDone(true);
    setCursor(ticks.length);
    if (!doneFiredRef.current) {
      doneFiredRef.current = true;
      sinksRef.current.onDone?.();
    }
  };

  // Auto-play: schedule the tick at the cursor; on fire, apply, advance, and chain the next.
  const scheduleNext = () => {
    if (timerRef.current !== null) return; // already scheduled
    const i = cursorRef.current;
    if (i >= ticks.length) {
      finish();
      return;
    }
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      ticks[i].apply();
      setCursor(i + 1);
      scheduleNext();
    }, ticks[i].delay);
  };

  // Apply the first beat, then hold paused, once the gate opens. Guarded on the persistent cursor
  // ref so StrictMode's mount → unmount → remount effect probe can't re-apply (and thus duplicate)
  // the first turn.
  const begin = () => {
    if (ticks.length === 0) {
      // Nothing to play: `done` already initialised true — just fire onDone once.
      if (!doneFiredRef.current) {
        doneFiredRef.current = true;
        sinksRef.current.onDone?.();
      }
      return;
    }
    if (cursorRef.current === 0) {
      applyRange(0, firstBoundary);
      setCursor(firstBoundary);
    }
    // Opt-in auto-play: stream on from the first beat rather than holding paused. Kept outside the
    // first-beat guard (and idempotent via scheduleNext's own timer guard) so a StrictMode remount
    // — whose cleanup clears the pending timer — reschedules instead of stalling paused.
    if (autoPlay && cursorRef.current < ticks.length) {
      setPlaying(true);
      scheduleNext();
    }
  };

  // Jump straight to the end state, with onDone pre-armed so completion here is silent.
  const settle = () => {
    applyRange(cursorRef.current, ticks.length);
    clearPending();
    setPlaying(false);
    setDone(true);
    setCursor(ticks.length);
    doneFiredRef.current = true;
  };

  useEffect(() => {
    if (settledRef.current) {
      settle();
      return clearPending;
    }
    if (!start) return;
    begin();
    return clearPending;
    // Playback is driven imperatively via refs; the gate is a one-way latch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start]);

  // Rewind when the tour steps back. The gate is read from a ref so reopening it is the `start`
  // effect's job alone: a Back that also closes the gate (stepping off a playback step) leaves the
  // player pristine, ready to run from beat 0 when the visitor arrives at the step again.
  const startRef = useRef(start);
  startRef.current = start;
  const runIdRef = useRef(options.runId);
  useEffect(() => {
    if (options.runId === runIdRef.current) return; // mount, or an unrelated re-render
    runIdRef.current = options.runId;
    clearPending();
    setPlaying(false);
    setDone(ticks.length === 0);
    doneFiredRef.current = false;
    setCursor(0);
    sinksRef.current.reset();
    if (settledRef.current) settle();
    else if (startRef.current) begin();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options.runId]);

  const play = () => {
    if (done || cursorRef.current >= ticks.length) return;
    setPlaying(true);
    scheduleNext();
  };

  const pause = () => {
    clearPending();
    setPlaying(false);
  };

  const stepForward = () => {
    clearPending();
    setPlaying(false);
    const c = cursorRef.current;
    if (c >= ticks.length) return;
    const to = nextBoundary(c);
    applyRange(c, to);
    if (to >= ticks.length) finish();
    else setCursor(to);
  };

  const stepBackward = () => {
    clearPending();
    setPlaying(false);
    const c = cursorRef.current;
    const target = Math.max(firstBoundary, prevBoundary(c));
    if (target >= c) return; // already at (or before) the first turn
    sinksRef.current.reset();
    applyRange(0, target);
    setCursor(target);
  };

  const skipToEnd = () => {
    applyRange(cursorRef.current, ticks.length);
    finish();
  };

  return {
    playing,
    done,
    atStart: cursor <= firstBoundary,
    atEnd: done,
    play,
    pause,
    stepForward,
    stepBackward,
    skipToEnd,
  };
}
