// The code surface: everything the student is allowed to see of the AI's tool.
//
// The help text is not a description someone wrote — it is the output of running
// the tool's own `--help` in the sandbox. That is deliberate: a panel the AI
// described could drift from the tool that exists, and the student would have no
// way to tell. If a tool has no working `--help`, what it actually said appears
// here, error and all, which is itself information worth acting on.
import type { AidevState } from '../../lib/protocol';

type Props = {
  state: AidevState;
  open: boolean;
  onToggle: () => void;
};

export function AidevSurfacePanel({ state, open, onToggle }: Props) {
  return (
    <div className="aidev-surface">
      <button
        className="aidev-surface__header"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls="aidev-surface-body"
      >
        <span className="aidev-surface__caret" aria-hidden="true">{open ? '▾' : '▸'}</span>
        <span className="panel-title">The tool</span>
        <span className="aidev-surface__contract">
          {state.invocation_contract || 'no invocation contract set'}
        </span>
      </button>
      {open && (
        <div className="aidev-surface__body" id="aidev-surface-body">
          {!state.tool_exists ? (
            <p className="aidev-surface__empty">
              The AI hasn't written the tool yet. Tell it what you need in the chat.
            </p>
          ) : state.help_text ? (
            <>
              <p className="aidev-surface__caption">Output of <code>--help</code>:</p>
              <pre className="aidev-surface__help">{state.help_text}</pre>
              <p className="aidev-surface__note">
                This is all you can see of the tool. To find out how it behaves,
                run it with inputs you choose.
              </p>
            </>
          ) : (
            <p className="aidev-surface__empty">
              The tool exists but produced no help output.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
