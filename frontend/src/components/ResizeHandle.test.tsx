import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, fireEvent } from '@testing-library/react';
import { ResizeHandle } from './ResizeHandle';

describe('ResizeHandle', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('calls onResize with pixel delta during mousemove after mousedown', () => {
    const onResize = vi.fn();
    const { container } = render(
      <ResizeHandle direction="horizontal" onResize={onResize} />
    );
    const handle = container.firstChild as HTMLElement;

    fireEvent.mouseDown(handle, { clientX: 100, clientY: 0 });
    fireEvent.mouseMove(window, { clientX: 130, clientY: 0 });

    expect(onResize).toHaveBeenCalledWith(30);
  });

  it('reports delta from drag-start origin, not per-frame', () => {
    const onResize = vi.fn();
    const { container } = render(
      <ResizeHandle direction="horizontal" onResize={onResize} />
    );
    const handle = container.firstChild as HTMLElement;

    fireEvent.mouseDown(handle, { clientX: 100, clientY: 0 });
    fireEvent.mouseMove(window, { clientX: 110, clientY: 0 });
    fireEvent.mouseMove(window, { clientX: 130, clientY: 0 });

    expect(onResize).toHaveBeenNthCalledWith(1, 10);
    expect(onResize).toHaveBeenNthCalledWith(2, 30);
  });

  it('does not call onResize after mouseup', () => {
    const onResize = vi.fn();
    const { container } = render(
      <ResizeHandle direction="horizontal" onResize={onResize} />
    );
    const handle = container.firstChild as HTMLElement;

    fireEvent.mouseDown(handle, { clientX: 100, clientY: 0 });
    fireEvent.mouseMove(window, { clientX: 130, clientY: 0 });
    fireEvent.mouseUp(window);
    fireEvent.mouseMove(window, { clientX: 160, clientY: 0 });

    expect(onResize).toHaveBeenCalledTimes(1);
  });

  it('uses vertical delta for vertical direction', () => {
    const onResize = vi.fn();
    const { container } = render(
      <ResizeHandle direction="vertical" onResize={onResize} />
    );
    const handle = container.firstChild as HTMLElement;

    fireEvent.mouseDown(handle, { clientX: 0, clientY: 200 });
    fireEvent.mouseMove(window, { clientX: 0, clientY: 250 });

    expect(onResize).toHaveBeenCalledWith(50);
  });

  it('renders horizontal resize cursor for horizontal direction', () => {
    const { container } = render(
      <ResizeHandle direction="horizontal" onResize={vi.fn()} />
    );
    const handle = container.firstChild as HTMLElement;
    expect(handle.className).toContain('resize-handle--horizontal');
  });

  it('renders vertical resize cursor for vertical direction', () => {
    const { container } = render(
      <ResizeHandle direction="vertical" onResize={vi.fn()} />
    );
    const handle = container.firstChild as HTMLElement;
    expect(handle.className).toContain('resize-handle--vertical');
  });

  it('calls onDragStart when mousedown occurs', () => {
    const onDragStart = vi.fn();
    const { container } = render(
      <ResizeHandle direction="horizontal" onResize={vi.fn()} onDragStart={onDragStart} />
    );
    const handle = container.firstChild as HTMLElement;

    fireEvent.mouseDown(handle, { clientX: 100, clientY: 0 });
    expect(onDragStart).toHaveBeenCalledTimes(1);
  });
});
