import { describe, expect, it, vi } from 'vitest';
import { renderHook } from '@testing-library/react';
import type { MouseEvent as ReactMouseEvent } from 'react';
import { useBackdropClose } from './useBackdropClose';

// A backdrop press: target and currentTarget are the same overlay element.
const overlay = {} as EventTarget;
const inner = {} as EventTarget;

function ev(target: EventTarget): ReactMouseEvent {
  return { target, currentTarget: overlay } as unknown as ReactMouseEvent;
}

describe('useBackdropClose', () => {
  it('closes when the press and the click both land on the backdrop', () => {
    const onClose = vi.fn();
    const { result } = renderHook(() => useBackdropClose(onClose));

    result.current.onMouseDown(ev(overlay));
    result.current.onClick(ev(overlay));

    expect(onClose).toHaveBeenCalledOnce();
  });

  it('does not close when the gesture started inside the modal (resize drag)', () => {
    const onClose = vi.fn();
    const { result } = renderHook(() => useBackdropClose(onClose));

    // Press begins on the dialog (e.g. the resize grip), release lands on the
    // backdrop so the browser reports a click on the overlay.
    result.current.onMouseDown(ev(inner));
    result.current.onClick(ev(overlay));

    expect(onClose).not.toHaveBeenCalled();
  });

  it('does not close when the click target is inner content', () => {
    const onClose = vi.fn();
    const { result } = renderHook(() => useBackdropClose(onClose));

    result.current.onMouseDown(ev(overlay));
    result.current.onClick(ev(inner));

    expect(onClose).not.toHaveBeenCalled();
  });

  it('resets between gestures so an inner press does not close on a later backdrop click', () => {
    const onClose = vi.fn();
    const { result } = renderHook(() => useBackdropClose(onClose));

    result.current.onMouseDown(ev(overlay));
    result.current.onClick(ev(overlay));
    expect(onClose).toHaveBeenCalledTimes(1);

    result.current.onMouseDown(ev(inner));
    result.current.onClick(ev(overlay));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('is inert when onClose is undefined', () => {
    const { result } = renderHook(() => useBackdropClose(undefined));

    result.current.onMouseDown(ev(overlay));
    expect(() => result.current.onClick(ev(overlay))).not.toThrow();
  });
});
