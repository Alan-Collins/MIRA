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

// The editor is bounded rather than free-growing: a pasted Dockerfile is
// arbitrarily long, and CodeMirror sized to its content pushed the page's
// layout past the viewport. With a max height it scrolls internally instead,
// which is what an editor should do. Expressed here rather than in CSS because
// CodeMirror needs the bound on `.cm-editor` itself to hand scrolling to its
// own scroller; a max-height on the wrapper alone would just clip.
const DEFAULT_MAX_HEIGHT = '55vh';

export interface DockerfileEditorProps {
  value: string;
  onChange: (next: string) => void;
  readOnly?: boolean;
  maxHeight?: string;
}

/**
 * The Dockerfile editing surface for a runner image.
 *
 * Editable by design: uploading a file only *seeds* this text, and the stored
 * text is the source of truth (the uploaded file is never re-read). The
 * edit → build → read-log → fix loop is the whole workflow, so forcing a
 * re-upload per typo would be hostile.
 */
export function DockerfileEditor({
  value,
  onChange,
  readOnly = false,
  maxHeight = DEFAULT_MAX_HEIGHT,
}: DockerfileEditorProps) {
  return (
    <CodeMirror
      value={value}
      height="100%"
      maxHeight={maxHeight}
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
