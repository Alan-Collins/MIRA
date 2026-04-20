import type { Language } from '../../lib/protocol';

interface EditableCodePanelProps {
  language: Language;
  value: string;
  onChange: (newCode: string) => void;
}

function filenameFor(language: Language): string {
  if (language === 'python') return 'solution.py';
  if (language === 'bash') return 'solution.sh';
  return 'solution.txt';
}

export function EditableCodePanel({ language, value, onChange }: EditableCodePanelProps) {
  return (
    <div className="code-panel">
      <div className="panel-header">
        <span className="panel-title">Code</span>
        <span className="filename-badge">{filenameFor(language)}</span>
      </div>
      <div className="code-scroll">
        <textarea
          className="editable-code"
          aria-label="code editor"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          spellCheck={false}
        />
      </div>
    </div>
  );
}
