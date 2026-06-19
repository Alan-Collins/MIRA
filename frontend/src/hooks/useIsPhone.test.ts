import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useIsPhone } from './useIsPhone';

type Listener = (e: { matches: boolean }) => void;

/**
 * Installs a controllable `window.matchMedia` mock. Returns a helper to flip the
 * match state and notify listeners, simulating a viewport crossing the breakpoint.
 */
function mockMatchMedia(initialMatches: boolean) {
  let matches = initialMatches;
  const listeners = new Set<Listener>();
  const mql = {
    get matches() {
      return matches;
    },
    media: '(max-width: 700px)',
    addEventListener: (_: string, l: Listener) => listeners.add(l),
    removeEventListener: (_: string, l: Listener) => listeners.delete(l),
  };
  window.matchMedia = vi.fn().mockReturnValue(mql) as unknown as typeof window.matchMedia;
  return {
    set(next: boolean) {
      matches = next;
      listeners.forEach((l) => l({ matches: next }));
    },
    listenerCount: () => listeners.size,
  };
}

describe('useIsPhone', () => {
  const original = window.matchMedia;
  beforeEach(() => {
    // jsdom does not implement matchMedia; each test installs its own mock.
  });
  afterEach(() => {
    window.matchMedia = original;
  });

  it('returns false when the viewport is above the phone breakpoint', () => {
    mockMatchMedia(false);
    const { result } = renderHook(() => useIsPhone());
    expect(result.current).toBe(false);
  });

  it('returns true when the viewport is below the phone breakpoint', () => {
    mockMatchMedia(true);
    const { result } = renderHook(() => useIsPhone());
    expect(result.current).toBe(true);
  });

  it('updates when the viewport crosses the breakpoint', () => {
    const ctrl = mockMatchMedia(false);
    const { result } = renderHook(() => useIsPhone());
    expect(result.current).toBe(false);
    act(() => ctrl.set(true));
    expect(result.current).toBe(true);
    act(() => ctrl.set(false));
    expect(result.current).toBe(false);
  });

  it('removes its listener on unmount', () => {
    const ctrl = mockMatchMedia(true);
    const { unmount } = renderHook(() => useIsPhone());
    expect(ctrl.listenerCount()).toBe(1);
    unmount();
    expect(ctrl.listenerCount()).toBe(0);
  });

  it('defaults to false when matchMedia is unavailable', () => {
    // @ts-expect-error simulate an environment without matchMedia
    window.matchMedia = undefined;
    const { result } = renderHook(() => useIsPhone());
    expect(result.current).toBe(false);
  });
});
