import { useEffect, useRef, useState, useLayoutEffect, type ReactNode } from 'react';

interface TooltipProps {
  text?: string;
  /** Rich tooltip body; renders instead of `text` when provided. */
  content?: ReactNode;
  children: ReactNode;
  delay?: number; // ms before showing; default 500
  placement?: 'above' | 'below';
}

export function Tooltip({ text, content, children, delay = 500, placement = 'above' }: TooltipProps) {
  const [visible, setVisible] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number } | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wrapperRef = useRef<HTMLSpanElement>(null);
  const tooltipRef = useRef<HTMLSpanElement>(null);

  function handleMouseEnter() {
    timerRef.current = setTimeout(() => setVisible(true), delay);
  }

  function handleMouseLeave() {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setVisible(false);
    setCoords(null);
  }

  // Drop a pending show-timer on unmount: a hover that ends by the wrapper
  // going away (a panel closing, a row deleted) fires no mouseleave, so the
  // timeout would otherwise wake up and set state on a gone component.
  useEffect(() => () => {
    if (timerRef.current !== null) clearTimeout(timerRef.current);
  }, []);

  useLayoutEffect(() => {
    if (!visible || !wrapperRef.current || !tooltipRef.current) return;
    const wr = wrapperRef.current.getBoundingClientRect();
    const tr = tooltipRef.current.getBoundingClientRect();
    const margin = 8;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let top = placement === 'below' ? wr.bottom + 6 : wr.top - tr.height - 6;
    top = Math.max(margin, Math.min(top, vh - tr.height - margin));

    let left = wr.left + wr.width / 2 - tr.width / 2;
    left = Math.max(margin, Math.min(left, vw - tr.width - margin));

    setCoords({ top, left });
  }, [visible, placement]);

  return (
    <span
      ref={wrapperRef}
      className="tooltip-wrapper"
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
    >
      {children}
      {visible && (
        <span
          ref={tooltipRef}
          className="tooltip"
          role="tooltip"
          style={coords
            ? { position: 'fixed', top: coords.top, left: coords.left, transform: 'none' }
            : { visibility: 'hidden' }}
        >
          {content ?? text}
        </span>
      )}
    </span>
  );
}
