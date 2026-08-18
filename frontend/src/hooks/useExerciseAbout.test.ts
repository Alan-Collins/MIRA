import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { useExerciseAbout } from './useExerciseAbout';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function respondWith(state: Record<string, string>) {
  mockFetch.mockImplementation((url: string) => {
    if (String(url).startsWith('/me/ui-state/')) {
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) });
    }
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ state }) });
  });
}

function putCalls() {
  return mockFetch.mock.calls.filter((c) => String(c[0]).startsWith('/me/ui-state/'));
}

beforeEach(() => {
  mockFetch.mockReset();
  sessionStorage.clear();
  localStorage.setItem('mira:token', 'tok');
});

describe('useExerciseAbout', () => {
  it('auto-opens on the student’s first entry to an exercise with a description', async () => {
    respondWith({});
    const { result } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));

    await waitFor(() => expect(result.current.open).toBe(true));
  });

  it('records the flag against the exercise when it auto-opens', async () => {
    respondWith({});
    const { result } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));
    await waitFor(() => expect(result.current.open).toBe(true));

    await waitFor(() => {
      const put = putCalls()[0];
      expect(put).toBeTruthy();
      expect(put[0]).toBe('/me/ui-state/exercise-about%3A7');
      expect(put[1].method).toBe('PUT');
    });
  });

  it('stays shut on a later entry to the same exercise', async () => {
    respondWith({ 'exercise-about:7': 'seen' });
    const { result } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));

    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(result.current.open).toBe(false);
    expect(putCalls()).toHaveLength(0);
  });

  it('still opens for a different exercise the student has not met', async () => {
    respondWith({ 'exercise-about:7': 'seen' });
    const { result } = renderHook(() => useExerciseAbout(8, 'Another brief.'));

    await waitFor(() => expect(result.current.open).toBe(true));
  });

  it('reopens on demand from the About button', async () => {
    respondWith({ 'exercise-about:7': 'seen' });
    const { result } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());

    act(() => result.current.show());
    expect(result.current.open).toBe(true);

    act(() => result.current.close());
    expect(result.current.open).toBe(false);
  });

  it('does not look anything up for an exercise with no description', async () => {
    respondWith({});
    const { result } = renderHook(() => useExerciseAbout(7, null));

    await waitFor(() => expect(result.current.open).toBe(false));
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('does not look anything up until the exercise id is known', async () => {
    respondWith({});
    renderHook(() => useExerciseAbout(null, 'Trace the loop.'));

    await waitFor(() => expect(mockFetch).not.toHaveBeenCalled());
  });

  it('holds back while suppressed, then opens once the suppression clears', async () => {
    respondWith({});
    const { result, rerender } = renderHook(
      ({ suppressed }: { suppressed: boolean }) => useExerciseAbout(7, 'Trace the loop.', suppressed),
      { initialProps: { suppressed: true } },
    );

    await waitFor(() => expect(result.current.open).toBe(false));
    expect(mockFetch).not.toHaveBeenCalled();

    rerender({ suppressed: false });
    await waitFor(() => expect(result.current.open).toBe(true));
  });

  it('does not open behind a modal that goes up while the lookup is in flight', async () => {
    let release: (v: unknown) => void = () => {};
    const gate = new Promise((r) => { release = r; });
    mockFetch.mockImplementation((url: string) => {
      if (String(url).startsWith('/me/ui-state/')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) });
      }
      return gate.then(() => ({ ok: true, status: 200, json: () => Promise.resolve({ state: {} }) }));
    });

    const { result, rerender } = renderHook(
      ({ suppressed }: { suppressed: boolean }) => useExerciseAbout(7, 'Trace the loop.', suppressed),
      { initialProps: { suppressed: false } },
    );
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());

    rerender({ suppressed: true });
    await act(async () => { release(null); });
    expect(result.current.open).toBe(false);
    expect(putCalls()).toHaveLength(0);

    rerender({ suppressed: false });
    await waitFor(() => expect(result.current.open).toBe(true));
  });

  it('opens while a manager impersonates a student, but files no flag against them', async () => {
    respondWith({});
    sessionStorage.setItem('mira:impersonating', 'alice');
    const { result } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));

    await waitFor(() => expect(result.current.open).toBe(true));
    expect(putCalls()).toHaveLength(0);
  });

  it('stays shut when the state lookup fails rather than nagging every session', async () => {
    mockFetch.mockReturnValue(Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) }));
    const { result } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));

    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(result.current.open).toBe(false);
  });

  it('auto-opens only once per mount, even after being closed', async () => {
    respondWith({});
    const { result, rerender } = renderHook(() => useExerciseAbout(7, 'Trace the loop.'));
    await waitFor(() => expect(result.current.open).toBe(true));

    act(() => result.current.close());
    rerender();

    await waitFor(() => expect(result.current.open).toBe(false));
  });
});
