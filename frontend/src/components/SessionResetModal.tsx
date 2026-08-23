type Props = {
  /** Opens the changelog so the student can read why. */
  onWhatChanged: () => void;
  /** Mints a fresh conversation and starts over. */
  onStartFresh: () => void;
};

/**
 * Shown when a manager reset this session.
 *
 * Two things it deliberately does *not* do. It does not say "archived" — the
 * previous conversation is still on screen behind it and still in the student's
 * history, and framing a reset as "replaced, and the old one is still readable"
 * lands very differently from framing it as a deletion. And it does not stop at
 * announcing the reset: the reason lives in the changelog, so getting there is
 * an action here rather than something to go hunting for.
 *
 * It has no dismiss control, because the session behind it is no longer the one
 * the exercise will use.
 */
export function SessionResetModal({ onWhatChanged, onStartFresh }: Props) {
  return (
    <div className="modal-overlay">
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label="Your session was reset"
      >
        <h3 className="modal-title">Your manager updated this exercise</h3>
        <p>
          Your session has been replaced with a fresh one. The conversation you
          had is still saved — you can read it here or from your exercise
          history.
        </p>
        <div className="modal-actions">
          <button className="btn-secondary" onClick={onWhatChanged}>
            Read what changed
          </button>
          <button className="btn-primary" onClick={onStartFresh}>
            Start fresh
          </button>
        </div>
      </div>
    </div>
  );
}
