import { memo } from 'react';
import { highlightCode } from '../../lib/markdown';

interface SourceViewProps {
  content: string;
  language: string;
}

/**
 * Read-only, syntax-highlighted snippet. Memoized on its two plain-string props:
 * React 19 re-applies `dangerouslySetInnerHTML` whenever the prop object changes
 * identity, so without this every render of the parent view re-highlighted the
 * snippet and rebuilt every line — in `PredictRunView` that is once per streamed
 * chunk of the coach's reply.
 */
export const SourceView = memo(function SourceView({ content, language }: SourceViewProps) {
  if (!content) {
    return <div className="code-empty">No code loaded.</div>;
  }
  const highlighted = highlightCode(content, language);
  const lines = highlighted.split('\n');
  return (
    <table className="code-table">
      <tbody>
        {lines.map((lineHtml, i) => (
          <tr key={i}>
            <td className="line-num">{i + 1}</td>
            <td
              className="line-code hljs"
              dangerouslySetInnerHTML={{ __html: lineHtml || '&ZeroWidthSpace;' }}
            />
          </tr>
        ))}
      </tbody>
    </table>
  );
});
