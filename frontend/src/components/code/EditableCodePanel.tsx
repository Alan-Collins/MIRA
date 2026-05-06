import CodeMirror from '@uiw/react-codemirror';
import { python } from '@codemirror/lang-python';
import { StreamLanguage } from '@codemirror/language';
import { shell } from '@codemirror/legacy-modes/mode/shell';
import { EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import { createTheme } from '@uiw/codemirror-themes';
import type { Language } from '../../lib/protocol';

function langExtension(language: Language) {
  if (language === 'python') return python();
  if (language === 'bash') return StreamLanguage.define(shell);
  return [];
}

// Reject transactions that would exceed 32000 chars
const maxLengthExtension = EditorState.changeFilter.of((tr) =>
  tr.newDoc.length <= 32000
);

// Accessible label so tests and screen readers can locate the editor
const ariaExtension = EditorView.contentAttributes.of({ 'aria-label': 'code editor' });

// Match MIRA's dark design tokens. Hex values mirror tokens.css so the theme
// also works in environments where CSS variables are not resolved (e.g. jsdom).
const miraTheme = createTheme({
  theme: 'dark',
  settings: {
    background: '#161b22',       // --surface
    foreground: '#e6edf3',       // --text
    caret: '#388bfd',            // --accent
    selection: '#388bfd33',      // --accent-glow
    gutterBackground: '#161b22', // --surface
    gutterForeground: '#8b949e', // --text-muted
    gutterBorder: '#30363d',     // --border
    lineHighlight: 'transparent',
  },
  styles: [],
});

export interface EditableCodePanelProps {
  language: Language;
  value: string;
  onChange: (newCode: string) => void;
  readOnly?: boolean;
}

function filenameFor(language: Language): string {
  if (language === 'python') return 'solution.py';
  if (language === 'bash') return 'solution.sh';
  return 'solution.txt';
}

export function EditableCodePanel({
  language,
  value,
  onChange,
  readOnly = false,
}: EditableCodePanelProps) {
  return (
    <div className="code-panel">
      <div className="panel-header">
        <span className="panel-title">Code</span>
        <span className="filename-badge">{filenameFor(language)}</span>
      </div>
      <div className="code-scroll code-scroll--cm">
        <CodeMirror
          value={value}
          extensions={[langExtension(language), maxLengthExtension, ariaExtension]}
          onChange={onChange}
          editable={!readOnly}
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
