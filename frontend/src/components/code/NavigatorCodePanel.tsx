import { useEffect, useRef, useState } from 'react';
import { CodePanel, EMPTY_CODE_STATE } from './CodePanel';
import type { CodeSnapshot } from '../../lib/protocol';

interface NavigatorCodePanelProps {
  history: CodeSnapshot[];
  historyIndex: number;
  onBack: () => void;
  onForward: () => void;
}

function languageToFilename(lang: string): string {
  if (lang === 'bash') return 'solution.sh';
  return 'solution.py';
}

export function NavigatorCodePanel({ history, historyIndex, onBack, onForward }: NavigatorCodePanelProps) {
  const isMulti = history.length >= 2;
  const isLatest = historyIndex === history.length - 1;
  const current = history[historyIndex];
  const hasDiff = historyIndex > 0;

  const [viewMode, setViewMode] = useState<'source' | 'diff'>('source');
  const prevLengthRef = useRef(0);
  useEffect(() => {
    const isNewSnapshot = history.length > prevLengthRef.current;
    prevLengthRef.current = history.length;
    if (!hasDiff) {
      setViewMode('source');
    } else if (isNewSnapshot) {
      setViewMode('diff');
    }
  }, [history.length, hasDiff]);

  const codeState = current
    ? {
        filename: languageToFilename(current.language),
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
