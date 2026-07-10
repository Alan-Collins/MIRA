import { useEffect, useRef, useState } from 'react';
import type { TerminalLine } from '../lib/protocol';

/**
 * Playback engine shared by both animated tour conversations (`TourPairCodingView`,
 * `TourMentorView`). A timeline of {@link ScriptEvent}s is compiled once on mount into a flat
 * array of atomic ticks, then replayed over the caller's state sinks via a chained-`setTimeout`
 * cursor. See `.scratch/guided_tour/design.md` §5–§6.
 */
export type ScriptEvent =
  | { kind: 'user-message'; text: string }
  | { kind: 'peer-stream'; sender: string; text: string } // token-streamed reply
  | { kind: 'system'; text: string } // tool-use pill (verbatim TOOL_NOTICES copy)
  | { kind: 'set-code'; code: string } // editor stage
  | { kind: 'terminal'; lines: TerminalLine[] } // stdout/stderr lines
  | { kind: 'pause'; ms: number }; // beat between turns (~3000)

/**
 * The state mutators the player drives. The chat mutators come straight from `useChatHistory`;
 * `setCode`/`setTermLines` are supplied only by the exercise view. Kept view-agnostic so both
 * session views reuse the same hook.
 */
export interface TourScriptSinks {
  appendUser: (text: string) => void;
  appendPeerDelta: (sender: string, delta: string) => void;
  endPeerStream: (ts?: string | null) => void;
  appendSystem: (text: string) => void;
  setCode?: (code: string) => void;
  setTermLines?: (updater: (prev: TerminalLine[]) => TerminalLine[]) => void;
  /** Fired once when the timeline completes (naturally or via skipToEnd). Views call advance(). */
  onDone?: () => void;
}

export interface TourScriptController {
  playing: boolean;
  done: boolean;
  pause: () => void;
  resume: () => void;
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

function compile(events: ScriptEvent[], sinksRef: { current: TourScriptSinks }): Tick[] {
  const ticks: Tick[] = [];
  for (const ev of events) {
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
      case 'pause':
        ticks.push({ delay: ev.ms, apply: () => {} });
        break;
    }
  }
  return ticks;
}

export interface UseTourScriptOptions {
  /**
   * Gate that holds playback until the tour is ready for it. Defaults to `true`
   * (start on mount). The pair-coding view keeps this `false` while its intro
   * modals highlight the interface, then flips it `true` on the playback step so
   * the scripted conversation never runs behind the still-open modals.
   */
  start?: boolean;
}

export function useTourScript(
  events: ScriptEvent[],
  sinks: TourScriptSinks,
  options: UseTourScriptOptions = {},
): TourScriptController {
  const start = options.start ?? true;

  // Keep the latest sinks reachable from tick closures without recompiling the timeline.
  const sinksRef = useRef(sinks);
  sinksRef.current = sinks;

  // Compile exactly once — the script is a stable constant for a given view.
  const ticksRef = useRef<Tick[] | null>(null);
  if (ticksRef.current === null) ticksRef.current = compile(events, sinksRef);
  const ticks = ticksRef.current;

  const cursorRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const doneFiredRef = useRef(false);

  const [playing, setPlaying] = useState(false);
  const [done, setDone] = useState(ticks.length === 0);

  const clearPending = () => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  const finish = () => {
    clearPending();
    setPlaying(false);
    setDone(true);
    if (!doneFiredRef.current) {
      doneFiredRef.current = true;
      sinksRef.current.onDone?.();
    }
  };

  // Schedule the tick at the current cursor; on fire, apply it, advance, and chain the next.
  const scheduleNext = () => {
    if (timerRef.current !== null) return; // already scheduled
    const i = cursorRef.current;
    if (i >= ticks.length) {
      finish();
      return;
    }
    const tick = ticks[i];
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      tick.apply();
      cursorRef.current = i + 1;
      scheduleNext();
    }, tick.delay);
  };

  // Kick off once the gate opens (immediately when `start` defaults to true).
  // The effect owns its own cleanup (clearPending), which keeps it balanced under
  // StrictMode's mount → unmount → remount probe: the simulated unmount tears down
  // the scheduled timer, and the remount reschedules it — rather than hanging with
  // `playing` set but nothing queued. scheduleNext() is idempotent (it no-ops while
  // a timer is pending) and cursorRef persists across the probe, so ticks are never
  // duplicated or skipped.
  useEffect(() => {
    if (!start) return;
    if (ticks.length === 0) {
      finish();
      return;
    }
    setPlaying(true);
    scheduleNext();
    return clearPending;
    // Playback is driven imperatively via refs; the gate is a one-way latch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start]);

  const pause = () => {
    if (done) return;
    clearPending();
    setPlaying(false);
  };

  const resume = () => {
    if (done || timerRef.current !== null) return;
    setPlaying(true);
    scheduleNext();
  };

  const skipToEnd = () => {
    clearPending();
    for (let i = cursorRef.current; i < ticks.length; i++) ticks[i].apply();
    cursorRef.current = ticks.length;
    finish();
  };

  return { playing, done, pause, resume, skipToEnd };
}
