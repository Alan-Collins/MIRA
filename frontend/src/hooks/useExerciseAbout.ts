import { useCallback, useEffect, useRef, useState } from 'react';
import { exerciseAboutKey, fetchUiState, setUiFlag } from '../lib/uiState';

const IMPERSONATING_KEY = 'mira:impersonating';

/**
 * Open state for an exercise's "About" window — the manager-authored
 * description.
 *
 * In most exercises the description *is* the brief, so waiting for the student
 * to discover the About button meant they often started without it. It now
 * opens itself on their first entry to that exercise and never again; the About
 * button (`show`) is how they get it back.
 *
 * Once per *exercise*, not per kind: the description is this exercise's brief,
 * so having met one says nothing about the next. The flag lives in
 * `user_ui_state` for the same reason `[kind-intro]` does — a per-browser flag
 * would re-show on a second device and could not be reset by a manager.
 *
 * `suppressed` holds the auto-show back while the view owns a competing modal —
 * the kind intro (which comes first, being about the kind rather than this
 * exercise) or a reset/entry modal. It is re-checked *after* the lookup too, so
 * a modal that goes up mid-flight does not get an About window over it; nothing
 * is recorded in that case, and the next un-suppressed render tries again.
 *
 * Like the kind intro, the flag is recorded when the window *opens*, so a
 * reload before dismissal does not re-nag, and a failed lookup stays shut
 * rather than showing something it cannot then record.
 */
export function useExerciseAbout(
  exerciseId: number | null,
  description: string | null,
  suppressed = false,
) {
  const [open, setOpen] = useState(false);
  // null until the lookup lands. Guards both the auto-show (once per mount) and
  // a redundant write when the About button is used.
  const seen = useRef<boolean | null>(null);
  // Read after the await, when `suppressed` may have changed under us.
  const suppressedRef = useRef(suppressed);
  suppressedRef.current = suppressed;

  const markSeen = useCallback(() => {
    if (seen.current === true) return;
    seen.current = true;
    // A manager impersonating a student would otherwise file this against the
    // student, marking a brief they never saw as met. Showing it is harmless;
    // recording it is not.
    if (sessionStorage.getItem(IMPERSONATING_KEY)) return;
    if (exerciseId !== null) void setUiFlag(exerciseAboutKey(exerciseId));
  }, [exerciseId]);

  useEffect(() => {
    if (suppressed || !description || exerciseId === null) return;
    if (seen.current !== null) return;

    let cancelled = false;
    (async () => {
      try {
        const state = await fetchUiState();
        if (cancelled || seen.current !== null) return;
        if (state[exerciseAboutKey(exerciseId)]) {
          seen.current = true;
          return;
        }
        // A modal went up while we were asking. Leave `seen` unset so this is
        // reconsidered once it closes.
        if (suppressedRef.current) return;
        markSeen();
        setOpen(true);
      } catch {
        // Leave it shut: showing a brief we cannot mark as seen would nag every
        // session.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [exerciseId, description, suppressed, markSeen]);

  const show = useCallback(() => {
    // Opening it by hand counts as having met it — otherwise a student who
    // reaches for About before the lookup lands is shown it again next session.
    markSeen();
    setOpen(true);
  }, [markSeen]);

  const close = useCallback(() => setOpen(false), []);

  return { open, show, close };
}
