import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchUiState, kindIntroKey, setUiFlag } from '../lib/uiState';
import type { ExerciseKind } from '../lib/exerciseCounts';
import { isTourActive } from '../tour/tourState';

const IMPERSONATING_KEY = 'mira:impersonating';

/**
 * Open state for an exercise kind's intro window.
 *
 * Auto-shows once, on the student's first ever session of that kind, then never
 * again — the `?` button (`show`) is how they get it back. Cases that must
 * never auto-show, because the flag would be wrong or the overlay unwelcome:
 *
 * - `suppressed` — the caller owns a competing entry modal, or a manager is
 *   test-driving a draft exercise (`isTest`). Re-evaluated if it clears.
 * - impersonation — the flag would be written against the student being
 *   impersonated, marking an intro they never saw as seen.
 * - the tour — it runs its own scripted overlays and makes no network calls.
 *
 * The flag is recorded when the window *opens*, not when it is dismissed, so a
 * reload before dismissal does not re-nag. A failed lookup stays shut rather
 * than showing something it cannot then record.
 *
 * `busy` is "this window is on screen, or might still put itself there" — what
 * a second entry overlay (the exercise's About window) waits on so the two
 * cannot land at once. It starts true, since the lookup has not run yet.
 */
export function useKindIntro(kind: ExerciseKind, suppressed = false) {
  const [open, setOpen] = useState(false);
  // Whether the auto-show decision is still outstanding. Every path out of the
  // effect clears it, including the ones that never reach the network.
  const [deciding, setDeciding] = useState(true);
  // null until the lookup lands. Guards both the auto-show (once per mount) and
  // a redundant write when the `?` button is used.
  const seen = useRef<boolean | null>(null);

  const markSeen = useCallback(() => {
    if (seen.current === true) return;
    seen.current = true;
    void setUiFlag(kindIntroKey(kind));
  }, [kind]);

  useEffect(() => {
    if (suppressed || seen.current !== null) {
      setDeciding(false);
      return;
    }
    if (isTourActive() || sessionStorage.getItem(IMPERSONATING_KEY)) {
      setDeciding(false);
      return;
    }

    let cancelled = false;
    setDeciding(true);
    (async () => {
      try {
        const state = await fetchUiState();
        if (cancelled || seen.current !== null) return;
        if (state[kindIntroKey(kind)]) {
          seen.current = true;
          return;
        }
        markSeen();
        setOpen(true);
      } catch {
        // Leave it shut: showing an intro we cannot mark as seen would nag
        // every session.
      } finally {
        if (!cancelled) setDeciding(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [kind, suppressed, markSeen]);

  const show = useCallback(() => {
    setDeciding(false);
    // Opening it by hand counts as having met it — otherwise a student who
    // reaches for `?` before the lookup lands is shown it again next session.
    markSeen();
    setOpen(true);
  }, [markSeen]);

  const close = useCallback(() => setOpen(false), []);

  return { open, busy: open || deciding, show, close };
}
