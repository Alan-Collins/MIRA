import { memo } from 'react';
import { computeDiff } from '../../lib/diff';
import { highlightCode } from '../../lib/markdown';

interface DiffViewProps {
  oldContent: string;
  newContent: string;
  language: string;
}

type DiffOps = ReturnType<typeof computeDiff>;

// New-side line number to show for each op (blank for deletions). Computed in a
// plain helper so the running counter isn't a reassigned variable in render.
function displayLineNumbers(ops: DiffOps): string[] {
  let lineNum = 1;
  return ops.map((op) => {
    if (op.type === 'del') return '';
    const num = String(lineNum);
    lineNum += 1;
    return num;
  });
}

/** Memoized for the same reason as `SourceView`: its props are plain strings, and
 * re-rendering rewrites every highlighted line's DOM. */
export const DiffView = memo(function DiffView({ oldContent, newContent, language }: DiffViewProps) {
  if (!oldContent && !newContent) {
    return <div className="code-empty">No diff available.</div>;
  }
  const oldLines = (oldContent || '').split('\n');
  const newLines = (newContent || '').split('\n');
  const ops = computeDiff(oldLines, newLines);
  const lineNums = displayLineNumbers(ops);

  return (
    <table className="code-table">
      <tbody>
        {ops.map((op, i) => {
          const rowClass = op.type === 'add' ? 'diff-add' : op.type === 'del' ? 'diff-del' : '';
          const marker = op.type === 'add' ? '+' : op.type === 'del' ? '−' : ' ';
          const displayNum = lineNums[i];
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
});
