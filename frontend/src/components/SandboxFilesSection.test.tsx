import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SandboxFilesSection } from './SandboxFilesSection';

vi.mock('../lib/auth', () => ({ getToken: () => 'tok' }));

function jsonResp(body: unknown, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) } as Response);
}

function listing(files: unknown[], status = 'ok') {
  return jsonResp({ status, files, computed_at: '2026-07-26T00:00:00Z' });
}

const ORDERS = { name: 'orders.csv', size_bytes: 2048, is_dir: false, uploaded: true, note: '' };
const SEEDED = { name: 'seed.txt', size_bytes: 8, is_dir: false, uploaded: false, note: '' };

describe('SandboxFilesSection', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('lists what the student will find, marking how each file got there', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS, SEEDED]));
    render(<SandboxFilesSection exerciseId={7} />);
    expect(await screen.findByText('orders.csv')).toBeInTheDocument();
    expect(screen.getByText('seed.txt')).toBeInTheDocument();
    expect(screen.getByText(/uploaded/i)).toBeInTheDocument();
    expect(screen.getByText(/from setup script/i)).toBeInTheDocument();
  });

  it('says the directory is empty when it genuinely is', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([]));
    render(<SandboxFilesSection exerciseId={7} />);
    expect(await screen.findByText(/nothing in the working directory/i)).toBeInTheDocument();
  });

  it('warns instead of claiming empty when the listing could not be derived', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([], 'unknown'));
    render(<SandboxFilesSection exerciseId={7} />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not/i);
  });

  it('saves an edited note for the whole map when the field loses focus', async () => {
    const fetchMock = vi.spyOn(global, 'fetch')
      .mockReturnValueOnce(listing([ORDERS, { ...SEEDED, note: 'kept' }]))
      .mockReturnValueOnce(listing([{ ...ORDERS, note: 'One row per order' }, { ...SEEDED, note: 'kept' }]));
    render(<SandboxFilesSection exerciseId={7} />);
    const field = await screen.findByLabelText('Note for orders.csv');
    await userEvent.type(field, 'One row per order');
    await userEvent.tab();

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe('/exercises/7/sandbox-files/notes');
    expect((init as RequestInit).method).toBe('PUT');
    expect(JSON.parse((init as RequestInit).body as string)).toEqual({
      notes: { 'orders.csv': 'One row per order', 'seed.txt': 'kept' },
    });
  });

  it('does not save when the note was not edited', async () => {
    const fetchMock = vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    render(<SandboxFilesSection exerciseId={7} />);
    const field = await screen.findByLabelText('Note for orders.csv');
    await userEvent.click(field);
    await userEvent.tab();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('re-runs the probe on demand and shows the new listing', async () => {
    const fetchMock = vi.spyOn(global, 'fetch')
      .mockReturnValueOnce(listing([ORDERS]))
      .mockReturnValueOnce(listing([{ ...SEEDED, name: 'fresh.txt' }]));
    render(<SandboxFilesSection exerciseId={7} />);
    await screen.findByText('orders.csv');

    await userEvent.click(screen.getByRole('button', { name: /refresh/i }));
    expect(await screen.findByText('fresh.txt')).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe('/exercises/7/sandbox-files/refresh');
    expect((init as RequestInit).method).toBe('POST');
  });

  it('reloads when the reload token changes, so uploads show up', async () => {
    const fetchMock = vi.spyOn(global, 'fetch')
      .mockReturnValueOnce(listing([]))
      .mockReturnValueOnce(listing([ORDERS]));
    const { rerender } = render(<SandboxFilesSection exerciseId={7} reloadToken={0} />);
    await screen.findByText(/nothing in the working directory/i);
    rerender(<SandboxFilesSection exerciseId={7} reloadToken={1} />);
    expect(await screen.findByText('orders.csv')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('shows directories as directories', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      listing([{ name: 'logs', size_bytes: 0, is_dir: true, uploaded: false, note: '' }]),
    );
    render(<SandboxFilesSection exerciseId={7} />);
    expect(await screen.findByText('logs/')).toBeInTheDocument();
    expect(screen.getByText('folder')).toBeInTheDocument();
  });
});
