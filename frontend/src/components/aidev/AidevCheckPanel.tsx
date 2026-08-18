// Submission, reveal, and the end-of-exercise debrief.
//
// A failed submission reports counts and nothing else. The failing checks'
// messages are reachable one at a time through Reveal, which is unlimited and
// free — the budget exists to stop the checks replacing the student's own
// testing, not to leave a stuck student with nowhere to go.
import type { AidevState } from '../../lib/protocol';

type Props = {
  state: AidevState;
  onSubmit: () => void;
  onReveal: () => void;
  onRevealHint: () => void;
  /**
   * The persona is mid-turn, so the tool in the sandbox is still the previous
   * build — a submission now would spend budget checking code the student has
   * already asked it to replace.
   */
  turnInFlight?: boolean;
  /**
   * The checks are already running in the sandbox. A second click would spend
   * another submission on the build being checked right now.
   */
  submitInFlight?: boolean;
};

function budgetLabel(state: AidevState): string {
  if (state.submission_limit === 0) return 'Unlimited submissions';
  const left = Math.max(0, state.submission_limit - state.submissions_used);
  return `${left} of ${state.submission_limit} submission${state.submission_limit === 1 ? '' : 's'} left`;
}

export function AidevCheckPanel({
  state, onSubmit, onReveal, onRevealHint, turnInFlight = false, submitInFlight = false,
}: Props) {
  const exhausted = state.submission_limit > 0 && state.submissions_used >= state.submission_limit;
  const passed = state.checks_total - state.checks_failed;
  const moreToReveal = state.checks_failed > state.revealed.length;
  // The other half of a submission's verdict: how much of the brief is still
  // unsaid. null means no submission has been spent yet, and 0 is a real answer
  // ("you have told it everything"), so compare explicitly.
  const open = state.decisions_open;
  const hintsLeft = open !== null && open > state.revealed_hints.length;

  return (
    <div className="aidev-checks">
      {state.complete ? (
        <>
          <p className="aidev-checks__verdict aidev-checks__verdict--pass">
            All {state.checks_total} checks passed. Exercise complete.
          </p>
          <div className="aidev-checks__debrief">
            <h4 className="aidev-checks__debrief-title">What your testing missed</h4>
            {state.missed_first_time.length === 0 ? (
              <p className="aidev-checks__debrief-intro">
                Your first submission passed every check — your own testing had
                already caught everything.
              </p>
            ) : (
              <>
                <p className="aidev-checks__debrief-intro">
                  These were still wrong the first time you submitted, so your own
                  testing hadn't caught them yet:
                </p>
                <ul className="aidev-checks__missed">
                  {state.missed_first_time.map((label) => (
                    <li key={label}>{label}</li>
                  ))}
                </ul>
              </>
            )}
          </div>
          {state.decisions.length > 0 && (
            <div className="aidev-checks__debrief">
              <h4 className="aidev-checks__debrief-title">What your brief left open</h4>
              <p className="aidev-checks__debrief-intro">
                These are the decisions your instructions didn't settle. The AI
                chose for you — here is what it chose.
              </p>
              <ul className="aidev-checks__decisions">
                {state.decisions.map(d => (
                  <li key={d.point_uid} className="aidev-checks__decision">
                    <span className="aidev-checks__decision-text">{d.text}</span>
                    <span className="aidev-checks__decision-reading">{d.reading}</span>
                    <span className={`badge ${d.pinned_by_student ? 'badge--ok' : 'badge--muted'}`}>
                      {d.pinned_by_student ? 'you specified this' : 'AI decided'}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      ) : (
        <>
          <div className="aidev-checks__bar">
            <button
              className="btn-primary"
              onClick={onSubmit}
              disabled={exhausted || !state.tool_exists || turnInFlight || submitInFlight}
              title={
                submitInFlight ? 'The checks are running.'
                : exhausted ? 'No submissions left.'
                : !state.tool_exists ? "The AI hasn't written the tool yet."
                : turnInFlight ? 'Wait for the AI to finish — the tool is still being rewritten.'
                : undefined
              }
            >
              {submitInFlight ? 'Checking…' : 'Submit for checking'}
            </button>
            <span className="aidev-checks__budget">{budgetLabel(state)}</span>
          </div>
          <p className="aidev-checks__hint">
            Running your own script is unlimited. Submitting spends one of your
            checks, so test the tool yourself first.
          </p>
          {state.submitted && (
            <p className="aidev-checks__verdict aidev-checks__verdict--fail">
              {state.checks_failed} of {state.checks_total} checks failed
              {passed > 0 && ` (${passed} passed)`}.
            </p>
          )}
          {open !== null && (
            <p className="aidev-checks__verdict aidev-checks__verdict--open">
              {open === 0
                ? `Your instructions have settled all ${state.decisions_total} decisions.`
                : `${open} of ${state.decisions_total} decisions are still yours to make — the AI has chosen for you until you say otherwise.`}
            </p>
          )}
          <div className="aidev-checks__reveals">
            {state.submitted && moreToReveal && (
              <button className="btn-secondary aidev-checks__reveal" onClick={onReveal}>
                Reveal a failing check
              </button>
            )}
            {hintsLeft && (
              <button className="btn-secondary aidev-checks__reveal" onClick={onRevealHint}>
                Get a hint about an open decision
              </button>
            )}
          </div>
          {state.revealed_hints.length > 0 && (
            <ul className="aidev-checks__hints">
              {state.revealed_hints.map(h => (
                <li key={h.point_uid} className="aidev-checks__hint-item">{h.hint}</li>
              ))}
            </ul>
          )}
          {state.revealed.length > 0 && (
            <ul className="aidev-checks__revealed">
              {state.revealed.map(r => (
                <li key={r.check_uid} className="aidev-checks__revealed-item">
                  <span className="aidev-checks__revealed-label">{r.label}</span>
                  {r.message && <pre className="aidev-checks__revealed-msg">{r.message}</pre>}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
