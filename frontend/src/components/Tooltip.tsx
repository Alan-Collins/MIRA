import { useRef, useState, type ReactNode } from 'react';

interface TooltipProps {
  text: string;
  children: ReactNode;
  delay?: number; // ms before showing; default 500
}

export function Tooltip({ text, children, delay = 500 }: TooltipProps) {
  const [visible, setVisible] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  function handleMouseEnter() {
    timerRef.current = setTimeout(() => setVisible(true), delay);
  }

  function handleMouseLeave() {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setVisible(false);
  }

  return (
    <span
      className="tooltip-wrapper"
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
    >
      {children}
      {visible && (
        <span className="tooltip" role="tooltip">
          {text}
        </span>
      )}
    </span>
  );
}
