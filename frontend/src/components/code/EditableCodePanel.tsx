import type { ReactNode } from 'react';
import CodeMirror from '@uiw/react-codemirror';
import { EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import { langExtension, miraTheme } from './codeSetup';
import { CapacityRing } from '../CapacityRing';
import type { Language } from '../../lib/protocol';

// Reject transactions that would exceed 32000 chars
const maxLengthExtension = EditorState.changeFilter.of((tr) =>
  tr.newDoc.length <= 32000
);

// Accessible label so tests and screen readers can locate the editor
const ariaExtension = EditorView.contentAttributes.of({ 'aria-label': 'code editor' });

export interface EditableCodePanelProps {
  language: Language;
  value: string;
  onChange: (newCode: string) => void;
  readOnly?: boolean;
  historyIndex?: number;
  historyLength?: number;
  onBack?: () => void;
  onForward?: () => void;
  /** Optional controls rendered at the right of the panel header (e.g. a view toggle). */
  headerActions?: ReactNode;
  /**
   * How many characters of this buffer can ride along with a chat turn. Set it
   * where the code is shared with a persona, so the ceiling is visible while
   * there is still room to act on it rather than only at the moment of sending.
   * The editor itself still accepts (and runs) far more than this.
   */
  shareBudget?: number;
  /**
   * Panel heading. Defaults to "Code" — override where the panel holds
   * something more specific than the exercise's own code, and where the
   * language is not otherwise stated anywhere on screen.
   */
  title?: string;
}

export function EditableCodePanel({
  language,
  value,
  onChange,
  readOnly = false,
  historyIndex,
  historyLength,
  onBack,
  onForward,
  headerActions,
  shareBudget,
  title,
}: EditableCodePanelProps) {
  const showNavBar = historyLength !== undefined && historyLength >= 2;
  return (
    <div className="code-panel">
      {showNavBar && (
        <div className="nav-history-bar">
          <button
            className="nav-arrow-btn"
            aria-label="Back"
            onClick={onBack}
            disabled={historyIndex === 0}
          >
            ←
          </button>
          <span className="nav-label">{(historyIndex ?? 0) + 1} / {historyLength}</span>
          <button
            className="nav-arrow-btn"
            aria-label="Forward"
            onClick={onForward}
            disabled={historyIndex === (historyLength ?? 1) - 1}
          >
            →
          </button>
        </div>
      )}
      <div className="panel-header">
        <span className="panel-title">{title ?? 'Code'}</span>
        {shareBudget !== undefined && (
          <CapacityRing label="Code" used={value.length} limit={shareBudget} />
        )}
        {headerActions}
      </div>
      {readOnly && (
        <div className="readonly-notice">Viewing past code — editing disabled</div>
      )}
      <div className="code-scroll code-scroll--cm">
        <CodeMirror
          value={value}
          extensions={[langExtension(language), maxLengthExtension, ariaExtension]}
          onChange={onChange}
          // Use EditorState.readOnly (not editable=false) so a locked editor stays
          // focusable and scrollable — students can scroll/select past-view code
          // while edits remain blocked.
          readOnly={readOnly}
          theme={miraTheme}
          basicSetup={{
            tabSize: 4,
            indentOnInput: true,
            lineNumbers: true,
          }}
          height="100%"
        />
      </div>
    </div>
  );
}
