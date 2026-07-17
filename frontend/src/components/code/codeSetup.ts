import { python } from '@codemirror/lang-python';
import { StreamLanguage } from '@codemirror/language';
import { shell } from '@codemirror/legacy-modes/mode/shell';
import { createTheme } from '@uiw/codemirror-themes';
import { tags as t } from '@lezer/highlight';
import type { Extension } from '@codemirror/state';
import type { Language } from '../../lib/protocol';

// Syntax-highlighting extension for the given language. Plaintext ('none' or
// anything unrecognised) gets no language extension.
export function langExtension(language: Language): Extension {
  if (language === 'python') return python();
  if (language === 'bash') return StreamLanguage.define(shell);
  return [];
}

// Match MIRA's dark design tokens. Hex values mirror tokens.css so the theme
// also works in environments where CSS variables are not resolved (e.g. jsdom).
// `styles` must be populated: an empty highlight style suppresses token colours
// entirely (no syntax highlighting), so map the common lezer tags to a GitHub-
// dark palette that reads well on the #161b22 surface.
export const miraTheme = createTheme({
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
  styles: [
    { tag: [t.comment, t.lineComment, t.blockComment], color: '#8b949e', fontStyle: 'italic' },
    { tag: [t.keyword, t.controlKeyword, t.moduleKeyword, t.operatorKeyword], color: '#ff7b72' },
    { tag: [t.string, t.special(t.string), t.regexp], color: '#a5d6ff' },
    { tag: [t.number, t.bool, t.atom, t.null], color: '#79c0ff' },
    { tag: [t.function(t.variableName), t.function(t.propertyName)], color: '#d2a8ff' },
    { tag: [t.definition(t.variableName), t.variableName, t.propertyName], color: '#e6edf3' },
    { tag: [t.typeName, t.className, t.namespace], color: '#ffa657' },
    { tag: [t.operator, t.punctuation, t.separator, t.bracket], color: '#e6edf3' },
    { tag: [t.attributeName], color: '#79c0ff' },
    { tag: [t.meta, t.processingInstruction], color: '#ffa657' },
    { tag: [t.invalid], color: '#f85149' },
  ],
});
