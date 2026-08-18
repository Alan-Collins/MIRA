import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { KindIntroButton } from './KindIntroButton';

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

beforeEach(() => {
  mockFetch.mockReset();
  sessionStorage.clear();
  localStorage.setItem('mira:token', 'tok');
});

describe('KindIntroButton', () => {
  it('auto-opens on a student’s first session of the kind', async () => {
    respondWith({});
    render(<KindIntroButton kind="pair_coding" />);

    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });

  it('records the flag when it auto-opens, so a reload does not re-nag', async () => {
    respondWith({});
    render(<KindIntroButton kind="pair_coding" />);
    await screen.findByRole('dialog');

    await waitFor(() => {
      const put = mockFetch.mock.calls.find((c) => String(c[0]).startsWith('/me/ui-state/'));
      expect(put).toBeTruthy();
      expect(put![0]).toBe('/me/ui-state/kind-intro%3Apair_coding');
      expect(put![1].method).toBe('PUT');
    });
  });

  it('stays shut when the student has already met this kind', async () => {
    respondWith({ 'kind-intro:pair_coding': 'seen' });
    render(<KindIntroButton kind="pair_coding" />);

    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('reopens on demand from the ? button', async () => {
    respondWith({ 'kind-intro:pair_coding': 'seen' });
    const user = userEvent.setup();
    render(<KindIntroButton kind="pair_coding" />);
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());

    await user.click(screen.getByRole('button', { name: /help/i }));

    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('does not auto-open while suppressed, but the ? button still works', async () => {
    respondWith({});
    const user = userEvent.setup();
    render(<KindIntroButton kind="pair_coding" suppressed />);

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(mockFetch).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: /help/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('does not auto-open while a manager is impersonating a student', async () => {
    respondWith({});
    sessionStorage.setItem('mira:impersonating', 'alice');
    render(<KindIntroButton kind="pair_coding" />);

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('stays shut when the state lookup fails rather than nagging every session', async () => {
    mockFetch.mockReturnValue(Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) }));
    render(<KindIntroButton kind="pair_coding" />);

    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('auto-opens only once per mount, even after being closed', async () => {
    respondWith({});
    const user = userEvent.setup();
    const { rerender } = render(<KindIntroButton kind="pair_coding" />);
    await screen.findByRole('dialog');

    await user.click(screen.getByRole('button', { name: 'Close' }));
    rerender(<KindIntroButton kind="pair_coding" />);

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });
});

describe('KindIntroButton — busy reporting', () => {
  it('reports busy until the lookup lands, stays busy while open, and clears on close', async () => {
    respondWith({});
    const user = userEvent.setup();
    const onBusyChange = vi.fn();
    render(<KindIntroButton kind="pair_coding" onBusyChange={onBusyChange} />);

    expect(onBusyChange).toHaveBeenLastCalledWith(true);
    await screen.findByRole('dialog');
    expect(onBusyChange).toHaveBeenLastCalledWith(true);

    await user.click(screen.getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
  });

  it('clears busy when it decides to stay shut', async () => {
    respondWith({ 'kind-intro:pair_coding': 'seen' });
    const onBusyChange = vi.fn();
    render(<KindIntroButton kind="pair_coding" onBusyChange={onBusyChange} />);

    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
  });

  it('clears busy while suppressed, so nothing downstream waits on an intro that is off', async () => {
    respondWith({});
    const onBusyChange = vi.fn();
    render(<KindIntroButton kind="pair_coding" suppressed onBusyChange={onBusyChange} />);

    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
  });

  it('clears busy when the lookup fails', async () => {
    mockFetch.mockReturnValue(Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) }));
    const onBusyChange = vi.fn();
    render(<KindIntroButton kind="pair_coding" onBusyChange={onBusyChange} />);

    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
  });
});
