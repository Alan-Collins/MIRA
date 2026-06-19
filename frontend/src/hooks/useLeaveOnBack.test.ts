import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useLeaveOnBack } from './useLeaveOnBack';

describe('useLeaveOnBack', () => {
  beforeEach(() => {
    window.history.replaceState(null, '');
  });
  afterEach(() => {
    window.history.replaceState(null, '');
  });

  it('calls onBack when a popstate event fires', () => {
    const onBack = vi.fn();
    renderHook(() => useLeaveOnBack(onBack));
    act(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it('uses the latest callback without re-registering the listener', () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(({ cb }) => useLeaveOnBack(cb), {
      initialProps: { cb: first },
    });
    rerender({ cb: second });
    act(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });

  it('does not call onBack after unmount', () => {
    const onBack = vi.fn();
    const { unmount } = renderHook(() => useLeaveOnBack(onBack));
    unmount();
    act(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    expect(onBack).not.toHaveBeenCalled();
  });
});
