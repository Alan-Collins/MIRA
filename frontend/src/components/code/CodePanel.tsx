import { useEffect, useState } from 'react';
import type { Language } from '../../lib/protocol';
import { SourceView } from './SourceView';
import { DiffView } from './DiffView';

export interface CodeState {
  filename: string;
  language: Language;
  content: string;
  oldContent: string;
  newContent: string;
  hasDiff: boolean;
}

export const EMPTY_CODE_STATE: CodeState = {
  filename: 'untitled.py',
  language: 'python',
  content: '',
  oldContent: '',
  newContent: '',
  hasDiff: false,
};

type Mode = 'source' | 'diff';

interface CodePanelProps {
  state: CodeState;
  viewMode?: Mode;
  onViewModeChange?: (mode: Mode) => void;
}

export function CodePanel({ state, viewMode, onViewModeChange }: CodePanelProps) {
  const [internalMode, setInternalMode] = useState<Mode>('source');

  useEffect(() => {
    if (viewMode === undefined) {
      if (state.hasDiff) setInternalMode('diff');
      else setInternalMode('source');
    }
  }, [state.hasDiff, state.content, viewMode]);

  const mode = viewMode !== undefined ? viewMode : internalMode;
  const handleModeChange = (m: Mode) => {
    if (onViewModeChange) onViewModeChange(m);
    else setInternalMode(m);
  };

  const lang = state.language === 'none' ? 'plaintext' : state.language;

  return (
    <div className="code-panel">
      <div className="panel-header">
        <span className="panel-title">Code</span>
        <span className="filename-badge">{state.filename}</span>
        {state.hasDiff && (
          <div className="mode-toggle">
            <button
              className={`mode-btn ${mode === 'source' ? 'active' : ''}`}
              onClick={() => handleModeChange('source')}
            >
              Source
            </button>
            <button
              className={`mode-btn ${mode === 'diff' ? 'active' : ''}`}
              onClick={() => handleModeChange('diff')}
            >
              Diff
            </button>
          </div>
        )}
      </div>
      <div className="code-scroll">
        {mode === 'source' ? (
          <SourceView content={state.content} language={lang} />
        ) : (
          <DiffView oldContent={state.oldContent} newContent={state.newContent} language={lang} />
        )}
      </div>
    </div>
  );
}
