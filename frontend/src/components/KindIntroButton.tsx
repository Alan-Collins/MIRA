import { useEffect } from 'react';
import { KindIntroModal } from './KindIntroModal';
import { useKindIntro } from '../hooks/useKindIntro';
import { getKindIntro } from '../help/kindIntros';
import type { ExerciseKind } from '../lib/exerciseCounts';

interface KindIntroButtonProps {
  kind: ExerciseKind;
  /**
   * Hold the auto-show back: the view has a competing entry modal up, or a
   * manager is test-driving a draft. The `?` button still works, and the
   * auto-show is reconsidered if this clears.
   */
  suppressed?: boolean;
  /**
   * Reports "the intro is up, or may still put itself up". A view with a second
   * entry overlay (the exercise's About window) holds that one back while this
   * is true, so the kind's introduction is read before the exercise's brief.
   */
  onBusyChange?: (busy: boolean) => void;
}

/**
 * The `?` in an exercise's top bar. Opens that exercise kind's intro window —
 * and opens it unprompted the first time a student ever runs an exercise of the
 * kind, which is the whole point: the help section is not where anyone looks
 * when they are trying to start.
 *
 * The plain single-topic `HelpButton` still serves pages that are not exercise
 * sessions (Settings, My Skills, Mentor Chat, the exercise library).
 */
export function KindIntroButton({ kind, suppressed = false, onBusyChange }: KindIntroButtonProps) {
  const { open, busy, show, close } = useKindIntro(kind, suppressed);
  const label = `Help for this exercise: ${getKindIntro(kind)?.title ?? kind}`;

  useEffect(() => {
    onBusyChange?.(busy);
  }, [busy, onBusyChange]);

  return (
    <>
      <button
        type="button"
        className="help-trigger"
        aria-label={label}
        title={label}
        onClick={show}
      >
        ?
      </button>
      {open && <KindIntroModal kind={kind} onClose={close} />}
    </>
  );
}
