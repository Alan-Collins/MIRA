import { computeDiff } from '../../lib/diff';
import { highlightCode } from '../../lib/markdown';

interface DiffViewProps {
  oldContent: string;
  newContent: string;
  language: string;
}

export function DiffView({ oldContent, newContent, language }: DiffViewProps) {
  if (!oldContent && !newContent) {
    return <div className="code-empty">No diff available.</div>;
  }
  const oldLines = (oldContent || '').split('\n');
  const newLines = (newContent || '').split('\n');
  const ops = computeDiff(oldLines, newLines);

  let lineNum = 1;
  return (
    <table className="code-table">
      <tbody>
        {ops.map((op, i) => {
          const rowClass = op.type === 'add' ? 'diff-add' : op.type === 'del' ? 'diff-del' : '';
          const marker = op.type === 'add' ? '+' : op.type === 'del' ? '−' : ' ';
          const displayNum = op.type === 'del' ? '' : String(lineNum);
          if (op.type !== 'del') lineNum += 1;
          const html = highlightCode(op.line, language) || '&ZeroWidthSpace;';
          return (
            <tr key={i} className={rowClass}>
              <td className="line-num">{displayNum}</td>
              <td className="diff-marker">{marker}</td>
              <td className="line-code hljs" dangerouslySetInnerHTML={{ __html: html }} />
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
