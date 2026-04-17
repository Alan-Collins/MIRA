import type { TerminalLine as TerminalLineData } from '../../lib/protocol';

export function TerminalLine({ line }: { line: TerminalLineData }) {
  const prompt = line.stream === 'stdin' ? '$ ' : line.stream === 'stdout' ? '  ' : null;
  return (
    <div className={`term-line ${line.stream}`}>
      {prompt !== null && <span className="term-prompt">{prompt}</span>}
      <span>{line.text}</span>
    </div>
  );
}
