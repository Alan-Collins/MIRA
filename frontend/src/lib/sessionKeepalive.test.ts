import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';

vi.mock('./auth', () => ({
  getToken: vi.fn(() => 'tok'),
  refreshSession: vi.fn(async () => true),
}));
vi.mock('../tour/tourState', () => ({
  isTourActive: vi.fn(() => false),
}));

import { getToken, refreshSession } from './auth';
import { isTourActive } from '../tour/tourState';
import { startSessionKeepalive, stopSessionKeepalive } from './sessionKeepalive';

const getTokenMock = vi.mocked(getToken);
const refreshMock = vi.mocked(refreshSession);
const tourMock = vi.mocked(isTourActive);

function fireActivity() {
  window.dispatchEvent(new Event('mousemove'));
}

beforeEach(() => {
  vi.useFakeTimers();
  refreshMock.mockClear();
  getTokenMock.mockReturnValue('tok');
  tourMock.mockReturnValue(false);
});

afterEach(() => {
  stopSessionKeepalive();
  vi.useRealTimers();
});

describe('sessionKeepalive', () => {
  it('refreshes on activity once the throttle interval has elapsed', () => {
    startSessionKeepalive();
    // Immediately after start the token is fresh, so activity does not refresh.
    fireActivity();
    expect(refreshMock).not.toHaveBeenCalled();

    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    fireActivity();
    expect(refreshMock).toHaveBeenCalledTimes(1);
  });

  it('throttles: repeated activity within the interval refreshes at most once', () => {
    startSessionKeepalive();
    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    fireActivity();
    fireActivity();
    fireActivity();
    expect(refreshMock).toHaveBeenCalledTimes(1);
  });

  it('does not refresh when no token is stored', () => {
    startSessionKeepalive();
    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    getTokenMock.mockReturnValue(null);
    fireActivity();
    expect(refreshMock).not.toHaveBeenCalled();
  });

  it('does not refresh during the guided tour', () => {
    startSessionKeepalive();
    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    tourMock.mockReturnValue(true);
    fireActivity();
    expect(refreshMock).not.toHaveBeenCalled();
  });

  it('stops refreshing after stopSessionKeepalive', () => {
    startSessionKeepalive();
    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    stopSessionKeepalive();
    fireActivity();
    expect(refreshMock).not.toHaveBeenCalled();
  });
});
