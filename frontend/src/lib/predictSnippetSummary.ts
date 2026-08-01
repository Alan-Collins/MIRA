// Collapsed-header summary for one predict-and-run snippet.
//
// The snippet editor is tall — a code field, a prompt, a setup script and the
// test-run panel — so the exercise form collapses snippets to a single header
// row, the way TA topics collapse (see taTopicSummary.ts). The code is the one
// thing that tells snippets apart, and the manager has already typed it, so the
// header names each snippet by its first line rather than asking for a label.

type SummarizableSnippet = {
  code: string;
  question?: string;
};

export type PredictionSnippetSummary = {
  /** First non-blank line of the code, '…'-suffixed when more follows. */
  headline: string;
  /** Which field the headline came from — 'empty' when there is nothing to show. */
  headlineKind: 'code' | 'prompt' | 'empty';
  /** Pieces still to fill in. Only the code is required. */
  missing: string[];
};

/** First non-blank line, trimmed, with '…' when later lines carry content too. */
function firstLine(text: string): string {
  const lines = (text ?? '').split('\n');
  const index = lines.findIndex((line) => line.trim() !== '');
  if (index === -1) return '';
  const hasMore = lines.slice(index + 1).some((line) => line.trim() !== '');
  return hasMore ? `${lines[index].trim()}…` : lines[index].trim();
}

export function summarizePredictionSnippet(snippet: SummarizableSnippet): PredictionSnippetSummary {
  const codeLine = firstLine(snippet.code);
  if (codeLine !== '') return { headline: codeLine, headlineKind: 'code', missing: [] };

  // No code yet: a snippet drafted prompt-first still gets a header a manager
  // can tell apart, and the missing-code warning does the nagging.
  const promptLine = firstLine(snippet.question ?? '');
  return promptLine !== ''
    ? { headline: promptLine, headlineKind: 'prompt', missing: ['code'] }
    : { headline: '', headlineKind: 'empty', missing: ['code'] };
}
