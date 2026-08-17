import { useState } from 'react';
import { CodePanel } from './CodePanel';
import { EMPTY_CODE_STATE } from './codeState';
import type { CodeSnapshot } from '../../lib/protocol';

interface NavigatorCodePanelProps {
  history: CodeSnapshot[];
  historyIndex: number;
  onBack: () => void;
  onForward: () => void;
  /**
   * Open on the source rather than jumping to the diff when the history grows.
   * Set where consecutive entries are separate pieces of work rather than
   * revisions of one — an `ai_assisted_dev` probe replay, where the diff
   * between two independent experiments says nothing. The toggle still works.
   */
  preferSource?: boolean;
  /** Overrides the filename in the header, where the default would mislead. */
  filename?: string;
}

function languageToFilename(lang: string): string {
  if (lang === 'bash') return 'solution.sh';
  return 'solution.py';
}

export function NavigatorCodePanel({
  history,
  historyIndex,
  onBack,
  onForward,
  preferSource = false,
  filename,
}: NavigatorCodePanelProps) {
  const isMulti = history.length >= 2;
  const isLatest = historyIndex === history.length - 1;
  const current = history[historyIndex];
  const hasDiff = historyIndex > 0;

  const [viewMode, setViewMode] = useState<'source' | 'diff'>('source');
  // Auto-switch view when the snapshot set changes: force source when there is
  // no diff to show, and jump to diff whenever a new snapshot arrives. Adjusting
  // state during render (React's recommended alternative to a setState effect).
  const [prevLength, setPrevLength] = useState(0);
  if (history.length !== prevLength) {
    const isNewSnapshot = history.length > prevLength;
    setPrevLength(history.length);
    if (!hasDiff || preferSource) setViewMode('source');
    else if (isNewSnapshot) setViewMode('diff');
  } else if (!hasDiff && viewMode !== 'source') {
    setViewMode('source');
  }

  const codeState = current
    ? {
        filename: filename ?? languageToFilename(current.language),
        language: current.language,
        content: current.content,
        oldContent: historyIndex > 0 ? history[historyIndex - 1].content : '',
        newContent: current.content,
        hasDiff: historyIndex > 0,
      }
    : EMPTY_CODE_STATE;

  const label = isLatest || !isMulti
    ? 'Current'
    : `Step ${historyIndex + 1} of ${history.length}`;

  return (
    <div className={`navigator-code-panel${isLatest || !isMulti ? '' : ' historical'}`}>
      {isMulti && (
        <div className="nav-history-bar">
          <button
            className="nav-arrow-btn"
            aria-label="Back"
            onClick={onBack}
            disabled={historyIndex === 0}
          >
            ←
          </button>
          <span className="nav-label">{label}</span>
          <button
            className="nav-arrow-btn"
            aria-label="Forward"
            onClick={onForward}
            disabled={isLatest}
          >
            →
          </button>
        </div>
      )}
      {!isMulti && (
        <div className="nav-history-bar nav-history-bar--single">
          <span className="nav-label">{label}</span>
        </div>
      )}
      <CodePanel state={codeState} viewMode={viewMode} onViewModeChange={setViewMode} />
    </div>
  );
}
