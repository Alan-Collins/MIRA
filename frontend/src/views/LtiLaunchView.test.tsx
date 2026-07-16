import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';

// Mock navigation — LtiLaunchView calls navigate() after a successful exchange.
const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

// Mock fetch so we control the /lti/exchange response.
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function exchangeResponse(ok: boolean, body: object, status = 200) {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve(body),
  } as Response);
}

function setHash(hash: string) {
  window.history.replaceState(null, '', hash);
}

async function renderLtiLaunchView() {
  vi.resetModules();
  const { LtiLaunchView } = await import('./LtiLaunchView');
  return render(<LtiLaunchView />);
}

describe('LtiLaunchView', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('exchanges the ticket, stores the session + auth-source marker, and navigates by role', async () => {
    setHash('#/lti-launch?ticket=tik-abc');
    mockFetch.mockReturnValueOnce(
      exchangeResponse(true, { token: 'jwt-1', role: 'user', username: 'lti:h:1' }),
    );
    await renderLtiLaunchView();

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/lti/exchange',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ ticket: 'tik-abc' }),
        }),
      );
    });
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('user-home'));
    expect(localStorage.getItem('mira:token')).toBe('jwt-1');
    expect(localStorage.getItem('mira:role')).toBe('user');
    expect(localStorage.getItem('mira:username')).toBe('lti:h:1');
    expect(localStorage.getItem('mira:auth-source')).toBe('lti');
  });

  it('navigates to manager home for a manager role', async () => {
    setHash('#/lti-launch?ticket=tik-mgr');
    mockFetch.mockReturnValueOnce(
      exchangeResponse(true, { token: 'jwt-m', role: 'manager', username: 'lti:h:2' }),
    );
    await renderLtiLaunchView();
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('manager-home'));
  });

  it('strips the ticket from the URL as soon as it is read', async () => {
    setHash('#/lti-launch?ticket=secret-ticket');
    mockFetch.mockReturnValueOnce(
      exchangeResponse(true, { token: 't', role: 'user', username: 'u' }),
    );
    await renderLtiLaunchView();
    // Synchronously after mount, the ticket is gone from the address bar.
    expect(window.location.hash).toBe('#/lti-launch');
    expect(window.location.href).not.toContain('secret-ticket');
  });

  it('clears a prior lti-session-expired flag on success', async () => {
    localStorage.setItem('mira:lti-session-expired', '1');
    setHash('#/lti-launch?ticket=tik');
    mockFetch.mockReturnValueOnce(
      exchangeResponse(true, { token: 't', role: 'user', username: 'u' }),
    );
    await renderLtiLaunchView();
    await waitFor(() => expect(mockNavigate).toHaveBeenCalled());
    expect(localStorage.getItem('mira:lti-session-expired')).toBeNull();
  });

  it('shows a re-open-from-Canvas message when the ticket is invalid', async () => {
    setHash('#/lti-launch?ticket=used-up');
    mockFetch.mockReturnValueOnce(
      exchangeResponse(false, { detail: 'Invalid or expired launch ticket' }, 401),
    );
    await renderLtiLaunchView();
    await waitFor(() =>
      expect(screen.getByText(/re-open mira from your canvas course/i)).toBeInTheDocument(),
    );
    expect(mockNavigate).not.toHaveBeenCalled();
    expect(localStorage.getItem('mira:token')).toBeNull();
  });

  it('shows the error message when there is no ticket in the URL', async () => {
    setHash('#/lti-launch');
    await renderLtiLaunchView();
    await waitFor(() =>
      expect(screen.getByText(/re-open mira from your canvas course/i)).toBeInTheDocument(),
    );
    expect(mockFetch).not.toHaveBeenCalled();
  });
});
