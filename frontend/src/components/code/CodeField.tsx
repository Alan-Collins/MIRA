import { useState } from 'react';
import type { MouseEvent as ReactMouseEvent } from 'react';
import CodeMirror from '@uiw/react-codemirror';
import { EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import { langExtension, miraTheme } from './codeSetup';
import type { Language } from '../../lib/protocol';

// Reject transactions that would exceed 32000 chars (mirrors EditableCodePanel).
const maxLengthExtension = EditorState.changeFilter.of((tr) => tr.newDoc.length <= 32000);

export interface CodeFieldProps {
  language: Language;
  value: string;
  onChange: (value: string) => void;
  // Accessible name for the editor's contenteditable, so form labels, screen
  // readers, and tests can locate this specific field.
  ariaLabel: string;
  placeholder?: string;
  minHeight?: string;
}

// A lean, form-oriented CodeMirror editor: syntax highlighting, auto-indentation,
// and line numbers, with none of EditableCodePanel's live-session chrome (nav
// bar, "Code" header, read-only notice). Use it as a drop-in replacement for a
// <textarea> that takes code input.
// How close to the wrapper's bottom-right corner a press counts as a grab of the
// native resize grip. The grip is drawn by the browser and fires no event of its
// own, so its corner is the only thing that identifies it.
const GRIP_SIZE_PX = 18;

export function CodeField({
  language,
  value,
  onChange,
  ariaLabel,
  placeholder,
  minHeight = '6rem',
}: CodeFieldProps) {
  // The editor grows with its content up to a cap, so a long document doesn't
  // run the form off the page. Once the author sizes the field by hand that cap
  // has to go: kept, it would clamp the editor inside a taller wrapper, leaving
  // a dragged-open field half empty.
  const [resized, setResized] = useState(false);

  function noteGripDrag(e: ReactMouseEvent<HTMLDivElement>) {
    if (resized) return;
    const box = e.currentTarget.getBoundingClientRect();
    if (box.right - e.clientX <= GRIP_SIZE_PX && box.bottom - e.clientY <= GRIP_SIZE_PX) {
      setResized(true);
    }
  }

  return (
    <div
      className={`code-field${resized ? ' code-field--resized' : ''}`}
      onMouseDown={noteGripDrag}
    >
      <CodeMirror
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        theme={miraTheme}
        minHeight={minHeight}
        extensions={[
          langExtension(language),
          maxLengthExtension,
          EditorView.lineWrapping,
          EditorView.contentAttributes.of({ 'aria-label': ariaLabel }),
        ]}
        basicSetup={{
          tabSize: 4,
          indentOnInput: true,
          lineNumbers: true,
          // No completion dropdown in a form field — it surfaced language keyword /
          // shell-command suggestions that aren't useful for authoring. Bracket/quote
          // auto-closing stays on (closeBrackets) so typing "(" still inserts ")".
          autocompletion: false,
          closeBrackets: true,
          // A form field doesn't want the editor grabbing global search/fold keys.
          highlightActiveLine: false,
          highlightActiveLineGutter: false,
        }}
      />
    </div>
  );
}
