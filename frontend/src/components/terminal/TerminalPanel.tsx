import type React from 'react';
import { useEffect, useRef } from 'react';
import type { TerminalLine as TerminalLineData } from '../../lib/protocol';
import { TerminalLine } from './TerminalLine';

interface TerminalPanelProps {
  lines: TerminalLineData[];
  lastRunAt: string | null;
  onClear?: () => void;
  style?: React.CSSProperties;
}

export function TerminalPanel({ lines, lastRunAt, onClear, style }: TerminalPanelProps) {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lines]);

  return (
    <div className="terminal-panel" style={style}>
      <div className="panel-header">
        <span className="panel-title">Output</span>
        {lastRunAt && <span className="term-status">last run {lastRunAt}</span>}
        {onClear && <button className="term-clear-btn" onClick={onClear}>clear</button>}
      </div>
      <div className="terminal-scroll" ref={scrollRef}>
        {lines.length === 0 ? (
          <div className="term-empty">No output yet — run some code to see results here.</div>
        ) : (
          lines.map((line, i) => <TerminalLine key={i} line={line} />)
        )}
      </div>
    </div>
  );
}
