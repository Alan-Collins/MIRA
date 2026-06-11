import '../styles/ResizeHandle.css';

interface ResizeHandleProps {
  direction: 'horizontal' | 'vertical';
  onResize: (delta: number) => void;
  onDragStart?: () => void;
}

export function ResizeHandle({ direction, onResize, onDragStart }: ResizeHandleProps) {
  const handleMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startY = e.clientY;

    onDragStart?.();

    const onMouseMove = (ev: MouseEvent) => {
      const delta = direction === 'horizontal'
        ? ev.clientX - startX
        : ev.clientY - startY;
      onResize(delta);
    };

    const onMouseUp = () => {
      window.removeEventListener('mousemove', onMouseMove);
      window.removeEventListener('mouseup', onMouseUp);
    };

    window.addEventListener('mousemove', onMouseMove);
    window.addEventListener('mouseup', onMouseUp);
  };

  const KEY_STEP = 16;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    const grow = direction === 'horizontal' ? 'ArrowRight' : 'ArrowDown';
    const shrink = direction === 'horizontal' ? 'ArrowLeft' : 'ArrowUp';
    if (e.key !== grow && e.key !== shrink) return;
    e.preventDefault();
    onDragStart?.();
    onResize(e.key === grow ? KEY_STEP : -KEY_STEP);
  };

  return (
    <div
      className={`resize-handle resize-handle--${direction}`}
      role="separator"
      tabIndex={0}
      // ARIA: a separator between side-by-side panes is itself vertical.
      aria-orientation={direction === 'horizontal' ? 'vertical' : 'horizontal'}
      aria-label={direction === 'horizontal' ? 'Resize panels left/right' : 'Resize panels up/down'}
      onMouseDown={handleMouseDown}
      onKeyDown={handleKeyDown}
    />
  );
}
