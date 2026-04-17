import { describe, it, expect, vi, beforeEach } from 'vitest';

// Import after each test resets localStorage via setup.ts

describe('getMainConvId', () => {
  beforeEach(() => {
    vi.resetModules();
  });

  it('returns a string starting with "main-"', async () => {
    const { getMainConvId } = await import('./convId');
    expect(getMainConvId()).toMatch(/^main-/);
  });

  it('returns the same ID on repeated calls (stable identity)', async () => {
    const { getMainConvId } = await import('./convId');
    const first = getMainConvId();
    const second = getMainConvId();
    expect(first).toBe(second);
  });

  it('persists to localStorage under the expected key', async () => {
    const { getMainConvId } = await import('./convId');
    const id = getMainConvId();
    expect(localStorage.getItem('aibil:main:conv_id')).toBe(id);
  });

  it('returns a different value after localStorage is manually cleared', async () => {
    const { getMainConvId } = await import('./convId');
    const first = getMainConvId();
    localStorage.clear();
    vi.resetModules();
    const { getMainConvId: getMainConvId2 } = await import('./convId');
    const second = getMainConvId2();
    // With very high probability (1/36^7) these will differ
    expect(second).toMatch(/^main-/);
    // Both are valid main IDs — the second was freshly generated
    expect(typeof second).toBe('string');
    expect(second).not.toBe(first);
  });

  it('returns a fallback ID (does not throw) when localStorage.getItem throws', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('storage blocked');
    });
    const { getMainConvId } = await import('./convId');
    expect(() => getMainConvId()).not.toThrow();
    const id = getMainConvId();
    expect(id).toMatch(/^main-/);
    vi.restoreAllMocks();
  });

  it('does not throw when localStorage.setItem throws', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockReturnValue(null);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('storage full');
    });
    const { getMainConvId } = await import('./convId');
    expect(() => getMainConvId()).not.toThrow();
    const id = getMainConvId();
    expect(id).toMatch(/^main-/);
    vi.restoreAllMocks();
  });
});

describe('getSupervisorConvId', () => {
  beforeEach(() => {
    vi.resetModules();
  });

  it('returns a string starting with "supervisor-"', async () => {
    const { getSupervisorConvId } = await import('./convId');
    expect(getSupervisorConvId()).toMatch(/^supervisor-/);
  });

  it('is stable across repeated calls', async () => {
    const { getSupervisorConvId } = await import('./convId');
    expect(getSupervisorConvId()).toBe(getSupervisorConvId());
  });

  it('uses the key "aibil:supervisor:conv_id"', async () => {
    const { getSupervisorConvId } = await import('./convId');
    const id = getSupervisorConvId();
    expect(localStorage.getItem('aibil:supervisor:conv_id')).toBe(id);
  });
});

describe('main and supervisor IDs are independent', () => {
  beforeEach(() => {
    vi.resetModules();
  });

  it('main and supervisor IDs stored under different keys do not collide', async () => {
    const { getMainConvId, getSupervisorConvId } = await import('./convId');
    const main = getMainConvId();
    const supervisor = getSupervisorConvId();
    expect(main).not.toBe(supervisor);
    expect(localStorage.getItem('aibil:main:conv_id')).toBe(main);
    expect(localStorage.getItem('aibil:supervisor:conv_id')).toBe(supervisor);
  });
});
