import CodeMirror from '@uiw/react-codemirror';
import { EditorState } from '@codemirror/state';
import { EditorView } from '@codemirror/view';
import { StreamLanguage } from '@codemirror/language';
import { dockerFile } from '@codemirror/legacy-modes/mode/dockerfile';
import { miraTheme } from './codeSetup';

// Matches the backend's DOCKERFILE_MAX_BYTES so an over-long paste is stopped
// at the keystroke rather than after a round trip.
const MAX_LENGTH = 64000;

const maxLengthExtension = EditorState.changeFilter.of(
  (tr) => tr.newDoc.length <= MAX_LENGTH
);

const ariaExtension = EditorView.contentAttributes.of({ 'aria-label': 'Dockerfile' });

export interface DockerfileEditorProps {
  value: string;
  onChange: (next: string) => void;
  readOnly?: boolean;
}

/**
 * The Dockerfile editing surface for a runner image.
 *
 * Editable by design: uploading a file only *seeds* this text, and the stored
 * text is the source of truth (the uploaded file is never re-read). The
 * edit → build → read-log → fix loop is the whole workflow, so forcing a
 * re-upload per typo would be hostile.
 */
export function DockerfileEditor({ value, onChange, readOnly = false }: DockerfileEditorProps) {
  return (
    <CodeMirror
      value={value}
      height="100%"
      theme={miraTheme}
      editable={!readOnly}
      readOnly={readOnly}
      extensions={[
        StreamLanguage.define(dockerFile),
        maxLengthExtension,
        ariaExtension,
        EditorView.lineWrapping,
      ]}
      onChange={onChange}
      basicSetup={{ lineNumbers: true, foldGutter: false, highlightActiveLine: !readOnly }}
    />
  );
}
