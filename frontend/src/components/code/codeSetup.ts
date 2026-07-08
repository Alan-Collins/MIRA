import { python } from '@codemirror/lang-python';
import { StreamLanguage } from '@codemirror/language';
import { shell } from '@codemirror/legacy-modes/mode/shell';
import { createTheme } from '@uiw/codemirror-themes';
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
  styles: [],
});
