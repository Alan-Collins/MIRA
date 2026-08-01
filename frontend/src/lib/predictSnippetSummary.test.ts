import { describe, it, expect } from 'vitest';
import { summarizePredictionSnippet } from './predictSnippetSummary';

describe('summarizePredictionSnippet', () => {
  it('uses the first line of the code as the headline', () => {
    const s = summarizePredictionSnippet({ code: 'print(len([1, 2]))', question: '' });
    expect(s.headline).toBe('print(len([1, 2]))');
    expect(s.headlineKind).toBe('code');
    expect(s.missing).toEqual([]);
  });

  it("marks a multi-line snippet's headline as truncated", () => {
    const s = summarizePredictionSnippet({ code: 'x = [1, 2]\ny = x\ny.append(3)', question: '' });
    expect(s.headline).toBe('x = [1, 2]…');
  });

  it('ignores leading and trailing blank lines', () => {
    const s = summarizePredictionSnippet({ code: '\n\n  print(1)  \n\n', question: '' });
    expect(s.headline).toBe('print(1)');
  });

  it('falls back to the prompt while the code is still empty', () => {
    const s = summarizePredictionSnippet({ code: '   ', question: 'What does this print?' });
    expect(s.headline).toBe('What does this print?');
    expect(s.headlineKind).toBe('prompt');
    expect(s.missing).toEqual(['code']);
  });

  it('reports an empty snippet with no headline of either kind', () => {
    const s = summarizePredictionSnippet({ code: '', question: '' });
    expect(s.headline).toBe('');
    expect(s.headlineKind).toBe('empty');
    expect(s.missing).toEqual(['code']);
  });

  it('tolerates a missing prompt', () => {
    expect(summarizePredictionSnippet({ code: 'ls -l' }).headline).toBe('ls -l');
  });
});
