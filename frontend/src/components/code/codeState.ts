import type { Language } from '../../lib/protocol';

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
