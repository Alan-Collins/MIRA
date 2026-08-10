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
  const [runInFlight, setRunInFlight] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const noteRunStarted = useCallback(() => {
    clearTimer();
    setRunInFlight(true);
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      setRunInFlight(false);
    }, RUN_BACKSTOP_MS);
  }, [clearTimer]);

  const noteRunFinished = useCallback(() => {
    clearTimer();
    setRunInFlight(false);
  }, [clearTimer]);

  // A view unmounted mid-run (navigating away, a session reset) must not leave
  // a timer holding a setState on a gone component.
  useEffect(() => clearTimer, [clearTimer]);

  return { runInFlight, noteRunStarted, noteRunFinished };
}
