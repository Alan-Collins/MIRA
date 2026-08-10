import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * How long the gate stays closed with no word from the server.
 *
 * Generous on purpose: it is a stuck-button backstop, not a timeout. The
 * sandbox has its own per-exercise limit (`run_timeout_s`, which a manager can
 * raise well past the 12s default), so anything tighter would re-enable Run
 * while a legitimate long run is still going.
 */
export const RUN_BACKSTOP_MS = 180_000;

/**
 * How long a persona turn may hold its gate closed with no word from the server.
 *
 * Same backstop reasoning as {@link RUN_BACKSTOP_MS}: long enough that a slow
 * turn is never cut short, short enough that a dropped reply does not leave the
 * buttons dead for the rest of the session.
 */
export const TURN_BACKSTOP_MS = 180_000;

/**
 * Gates the Run button on the run already in flight.
 *
 * Running code is not a message to the persona — it is a container — but both
 * frames used to share one per-user timer, so a double-click on Run came back
 * as "Please wait a moment before sending another message" in the chat panel.
 * The server now meters the two separately; this stops the second frame being
 * sent at all, which is the honest fix: a student clicking twice wants one run,
 * not a queued second one against a script they are still editing.
 *
 * Views call `noteRunStarted` where they send the frame and `noteRunFinished`
 * on every frame that ends a run — terminal output, a system notice (a failed
 * setup script, a busy runner), or a throttle notice.
 */
export function useRunGate() {
  const { inFlight, noteStarted, noteFinished } = useInFlightGate(RUN_BACKSTOP_MS);
  return {
    runInFlight: inFlight,
    noteRunStarted: noteStarted,
    noteRunFinished: noteFinished,
  };
}

/**
 * A boolean that is true between "I asked the server for something" and "the
 * server answered", with a backstop so a lost answer cannot wedge it on.
 *
 * The shape :func:`useRunGate` is built from, exposed separately because runs
 * are not the only thing worth gating on. The AI-assisted-development view
 * gates on the *persona's turn* as well: its reply streams `response_message`
 * while the `code` field is still being generated, so a finished-looking bubble
 * sits on screen for seconds during which the tool on disk is still the
 * previous build. Probing or submitting in that window tests the old tool.
 *
 * The caller decides which server frames end the wait, and should include every
 * plausible terminator — a gate that never opens is worse than one that opens
 * early.
 */
export function useInFlightGate(backstopMs: number) {
  const [inFlight, setInFlight] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const noteStarted = useCallback(() => {
    clearTimer();
    setInFlight(true);
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      setInFlight(false);
    }, backstopMs);
  }, [clearTimer, backstopMs]);

  const noteFinished = useCallback(() => {
    clearTimer();
    setInFlight(false);
  }, [clearTimer]);

  // A view unmounted mid-flight (navigating away, a session reset) must not
  // leave a timer holding a setState on a gone component.
  useEffect(() => clearTimer, [clearTimer]);

  return { inFlight, noteStarted, noteFinished };
}
