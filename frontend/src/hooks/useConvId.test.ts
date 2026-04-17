import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook } from '@testing-library/react';

// We mock getMainConvId to avoid localStorage side effects leaking into these tests
vi.mock('../lib/convId', () => ({
  getMainConvId: vi.fn(() => 'main-mocked-id'),
  getSupervisorConvId: vi.fn(() => 'supervisor-mocked-id'),
}));

function setLocationSearch(search: string) {
  Object.defineProperty(window, 'location', {
    value: { ...window.location, search },
    writable: true,
    configurable: true,
  });
}

describe('useConvId — non-popup mode', () => {
  beforeEach(() => setLocationSearch(''));
  afterEach(() => setLocationSearch(''));

  it('returns isPopup: false', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.isPopup).toBe(false);
  });

  it('returns parentConvId: null', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.parentConvId).toBeNull();
  });

  it('returns the convId from getMainConvId()', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.convId).toBe('main-mocked-id');
  });
});

describe('useConvId — popup mode (?popup=1&conv=X&parent=Y)', () => {
  beforeEach(() => setLocationSearch('?popup=1&conv=my-conv&parent=parent-conv'));
  afterEach(() => setLocationSearch(''));

  it('returns isPopup: true', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.isPopup).toBe(true);
  });

  it('returns convId from ?conv param', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.convId).toBe('my-conv');
  });

  it('returns parentConvId from ?parent param', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.parentConvId).toBe('parent-conv');
  });
});

describe('useConvId — popup mode without ?parent', () => {
  beforeEach(() => setLocationSearch('?popup=1&conv=my-conv'));
  afterEach(() => setLocationSearch(''));

  it('returns parentConvId: null when ?parent is absent', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.parentConvId).toBeNull();
  });

  it('returns isPopup: true', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.isPopup).toBe(true);
  });
});

describe('useConvId — popup mode without ?conv', () => {
  beforeEach(() => setLocationSearch('?popup=1'));
  afterEach(() => setLocationSearch(''));

  it('returns convId as empty string when ?conv is absent', async () => {
    const { useConvId } = await import('./useConvId');
    const { result } = renderHook(() => useConvId());
    expect(result.current.convId).toBe('');
  });
});
