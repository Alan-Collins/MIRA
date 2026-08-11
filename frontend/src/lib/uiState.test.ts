import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fetchUiState, setUiFlag, kindIntroKey } from './uiState';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({
    ok: status < 400,
    status,
    json: () => Promise.resolve(body),
  });
}

beforeEach(() => {
  mockFetch.mockReset();
  localStorage.setItem('mira:token', 'tok');
});

describe('kindIntroKey', () => {
  it('namespaces the flag by exercise kind', () => {
    expect(kindIntroKey('pair_coding')).toBe('kind-intro:pair_coding');
  });
});

describe('fetchUiState', () => {
  it('returns the state map', async () => {
    mockFetch.mockReturnValue(jsonResponse({ state: { 'kind-intro:pair_coding': 'seen' } }));
    await expect(fetchUiState()).resolves.toEqual({ 'kind-intro:pair_coding': 'seen' });
    expect(mockFetch).toHaveBeenCalledWith('/me/ui-state', expect.anything());
  });

  it('returns an empty map when the response has no state', async () => {
    mockFetch.mockReturnValue(jsonResponse({}));
    await expect(fetchUiState()).resolves.toEqual({});
  });

  it('rejects on a failed request so callers can stay silent', async () => {
    mockFetch.mockReturnValue(jsonResponse({}, 500));
    await expect(fetchUiState()).rejects.toThrow();
  });
});

describe('setUiFlag', () => {
  it('PUTs the value under the key', async () => {
    mockFetch.mockReturnValue(jsonResponse({ key: 'kind-intro:broken_code', value: 'seen' }));
    await setUiFlag('kind-intro:broken_code');

    const [url, init] = mockFetch.mock.calls[0];
    expect(url).toBe('/me/ui-state/kind-intro%3Abroken_code');
    expect(init.method).toBe('PUT');
    expect(JSON.parse(init.body)).toEqual({ value: 'seen' });
  });

  it('swallows a failed write — the modal has already been shown', async () => {
    mockFetch.mockReturnValue(Promise.reject(new Error('offline')));
    await expect(setUiFlag('kind-intro:broken_code')).resolves.toBeUndefined();
  });
});
