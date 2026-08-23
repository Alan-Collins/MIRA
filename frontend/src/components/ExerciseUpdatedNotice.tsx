type Props = {
  onWhatChanged: () => void;
  onDismiss: () => void;
  /** Offered only where the exercise allows a student-initiated restart. */
  onRestart?: () => void;
};

/**
 * A bar shown when the exercise changed but the session was kept.
 *
 * The student's work is intact and the conversation continues — so this offers
 * a choice rather than announcing an outcome. Restarting is *their* call, which
 * is the whole difference between this and `SessionResetModal`, and it is
 * dismissible because nothing here needs acting on.
 */
export function ExerciseUpdatedNotice({ onWhatChanged, onDismiss, onRestart }: Props) {
  return (
    <div className="exercise-updated-notice" role="status">
      <span className="exercise-updated-notice__text">
        Your manager updated this exercise. Your conversation is unaffected.
      </span>
      <button type="button" className="btn-link" onClick={onWhatChanged}>
        What changed
      </button>
      {onRestart && (
        <button type="button" className="btn-link" onClick={onRestart}>
          Start over
        </button>
      )}
      <button
        type="button"
        className="exercise-updated-notice__dismiss"
        aria-label="Dismiss this notice"
        onClick={onDismiss}
      >
        ✕
      </button>
    </div>
  );
}
