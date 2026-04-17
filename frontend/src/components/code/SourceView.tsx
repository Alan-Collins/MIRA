import { highlightCode } from '../../lib/markdown';

interface SourceViewProps {
  content: string;
  language: string;
}

export function SourceView({ content, language }: SourceViewProps) {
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
}
