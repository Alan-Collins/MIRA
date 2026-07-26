import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ExerciseDataFileList } from './ExerciseDataFileList';

vi.mock('../lib/auth', () => ({ getToken: () => 'tok' }));

function jsonResp(body: unknown, ok = true) {
  return Promise.resolve({ ok, status: ok ? 200 : 404, json: () => Promise.resolve(body) } as Response);
}

function listing(files: unknown[], status = 'ok') {
  return jsonResp({ status, files, computed_at: '2026-07-26T00:00:00Z' });
}

const ORDERS = {
  name: 'orders.csv',
  size_bytes: 2048,
  is_dir: false,
  uploaded: true,
  note: '',
};

describe('ExerciseDataFileList', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('reads the sandbox listing, not the raw uploaded-file list', async () => {
    const fetchMock = vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    render(<ExerciseDataFileList exerciseId={5} />);
    await screen.findByText('orders.csv');
    expect(fetchMock.mock.calls[0][0]).toBe('/exercises/5/sandbox-files');
  });

  it('renders filenames and sizes', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('orders.csv')).toBeInTheDocument();
    expect(screen.getByText('2.0 KB')).toBeInTheDocument();
  });

  it('counts the files in the header so the panel is noticeable when collapsed', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      listing([ORDERS, { ...ORDERS, name: 'notes.txt', uploaded: false }]),
    );
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('Files (2)')).toBeInTheDocument();
  });

  it('shows setup-script files alongside uploaded ones', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      listing([
        { name: 'logs', size_bytes: 0, is_dir: true, uploaded: false, note: '' },
        { ...ORDERS, uploaded: false },
      ]),
    );
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('logs/')).toBeInTheDocument();
    expect(screen.getByText('orders.csv')).toBeInTheDocument();
  });

  it('shows the manager note next to a file', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      listing([{ ...ORDERS, note: 'One row per order' }]),
    );
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('One row per order')).toBeInTheDocument();
  });

  it('says the files are openable by name, so students do not hunt for a path', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    render(<ExerciseDataFileList exerciseId={5} />);
    await screen.findByText('orders.csv');
    expect(screen.getByText(/open them by name/i)).toBeInTheDocument();
    expect(screen.getByText('open("orders.csv")')).toBeInTheDocument();
  });

  it('takes the open() example from a top-level file, not one inside a folder', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      listing([
        { name: 'archive', size_bytes: 0, is_dir: true, uploaded: false, note: '' },
        { name: 'archive/2025.csv', size_bytes: 4, is_dir: false, uploaded: false, note: '' },
        { ...ORDERS, uploaded: false },
      ]),
    );
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('open("orders.csv")')).toBeInTheDocument();
  });

  it('can be collapsed and expanded again', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    render(<ExerciseDataFileList exerciseId={5} />);
    const toggle = await screen.findByRole('button', { name: /files/i });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('orders.csv')).toBeNull();
    await userEvent.click(toggle);
    expect(await screen.findByText('orders.csv')).toBeInTheDocument();
  });

  it('renders nothing when the working directory is empty', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([]));
    const { container } = render(<ExerciseDataFileList exerciseId={5} />);
    await waitFor(() => expect(container.querySelector('.data-file-list')).toBeNull());
  });

  it('renders nothing when the listing could not be established', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([], 'unknown'));
    const { container } = render(<ExerciseDataFileList exerciseId={5} />);
    await waitFor(() => expect(container.querySelector('.data-file-list')).toBeNull());
  });

  it('renders nothing when the request fails', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(jsonResp({}, false));
    const { container } = render(<ExerciseDataFileList exerciseId={5} />);
    await waitFor(() => expect(container.querySelector('.data-file-list')).toBeNull());
  });

  it('does not fetch when exerciseId is null', () => {
    const fetchMock = vi.spyOn(global, 'fetch').mockReturnValue(listing([]));
    render(<ExerciseDataFileList exerciseId={null} />);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
