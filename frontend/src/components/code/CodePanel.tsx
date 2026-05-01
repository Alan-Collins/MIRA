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

export function CodePanel({ state }: { state: CodeState }) {
  const [mode, setMode] = useState<Mode>('source');

  useEffect(() => {
    if (state.hasDiff) setMode('diff');
    else setMode('source');
  }, [state.hasDiff, state.content]);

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
              onClick={() => setMode('source')}
            >
              Source
            </button>
            <button
              className={`mode-btn ${mode === 'diff' ? 'active' : ''}`}
              onClick={() => setMode('diff')}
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
