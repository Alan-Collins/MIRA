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

  return (
    <div
      className={`resize-handle resize-handle--${direction}`}
      onMouseDown={handleMouseDown}
    />
  );
}
