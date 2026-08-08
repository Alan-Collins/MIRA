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
};

function budgetLabel(state: AidevState): string {
  if (state.submission_limit === 0) return 'Unlimited submissions';
  const left = Math.max(0, state.submission_limit - state.submissions_used);
  return `${left} of ${state.submission_limit} submission${state.submission_limit === 1 ? '' : 's'} left`;
}

export function AidevCheckPanel({ state, onSubmit, onReveal }: Props) {
  const exhausted = state.submission_limit > 0 && state.submissions_used >= state.submission_limit;
  const passed = state.checks_total - state.checks_failed;
  const moreToReveal = state.checks_failed > state.revealed.length;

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
              disabled={exhausted || !state.tool_exists}
              title={
                exhausted ? 'No submissions left.'
                : !state.tool_exists ? "The AI hasn't written the tool yet."
                : undefined
              }
            >
              Submit for checking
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
          {state.submitted && moreToReveal && (
            <button className="btn-secondary aidev-checks__reveal" onClick={onReveal}>
              Reveal a failing check
            </button>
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
