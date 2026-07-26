import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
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

const dir = (name: string) => ({ name, size_bytes: 0, is_dir: true, uploaded: false, note: '' });
const file = (name: string, note = '') => ({ name, size_bytes: 12, is_dir: false, uploaded: false, note });

// A tree the old flat, depth-2 listing could not represent.
const NESTED = [
  dir('data'),
  dir('data/2025'),
  file('data/2025/sales.csv', 'One row per sale'),
  file('data/readme.txt'),
  file('top.txt'),
];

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

  it('counts files at every depth, and does not count directories', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing(NESTED));
    render(<ExerciseDataFileList exerciseId={5} />);
    // top.txt + data/readme.txt + data/2025/sales.csv = 3, and 2 directories.
    expect(await screen.findByText('Files (3)')).toBeInTheDocument();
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

  it('keeps the how-to-open hint out of the panel body, as a header tooltip', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    render(<ExerciseDataFileList exerciseId={5} />);
    await screen.findByText('orders.csv');
    // Not taking up room in the list itself...
    expect(screen.queryByText(/open them by name/i)).toBeNull();
    // ...but reachable by hovering the header.
    const wrapper = document.querySelector('.data-file-list__header .tooltip-wrapper')!;
    fireEvent.mouseEnter(wrapper);
    await act(async () => { await new Promise((r) => setTimeout(r, 600)); });
    const tip = screen.getByRole('tooltip');
    expect(tip).toHaveTextContent(/open them by name/i);
    expect(tip).toHaveTextContent('open("orders.csv")');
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
    await screen.findByText('orders.csv');
    const wrapper = document.querySelector('.data-file-list__header .tooltip-wrapper')!;
    fireEvent.mouseEnter(wrapper);
    await act(async () => { await new Promise((r) => setTimeout(r, 600)); });
    expect(screen.getByRole('tooltip')).toHaveTextContent('open("orders.csv")');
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

  it('nests files under their directory, labelled by basename', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing(NESTED));
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('data/')).toBeInTheDocument();
    // Shown by basename — the hierarchy carries the path.
    expect(screen.getByText('sales.csv')).toBeInTheDocument();
    expect(screen.queryByText('data/2025/sales.csv')).toBeNull();
    // Deeper entries are indented further than their parent.
    const depthOf = (label: string) =>
      Number(screen.getByText(label).closest('[data-depth]')!.getAttribute('data-depth'));
    expect(depthOf('data/')).toBe(0);
    expect(depthOf('2025/')).toBe(1);
    expect(depthOf('sales.csv')).toBe(2);
  });

  it('collapses a directory subtree without touching its siblings', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing(NESTED));
    render(<ExerciseDataFileList exerciseId={5} />);
    const dataToggle = await screen.findByRole('button', { name: /^data\/$/ });
    expect(screen.getByText('sales.csv')).toBeInTheDocument();

    await userEvent.click(dataToggle);
    expect(dataToggle).toHaveAttribute('aria-expanded', 'false');
    // The whole subtree goes, not just the immediate children.
    expect(screen.queryByText('sales.csv')).toBeNull();
    expect(screen.queryByText('readme.txt')).toBeNull();
    expect(screen.queryByText('2025/')).toBeNull();
    // A sibling at the same level is unaffected.
    expect(screen.getByText('top.txt')).toBeInTheDocument();

    await userEvent.click(dataToggle);
    expect(await screen.findByText('sales.csv')).toBeInTheDocument();
  });

  it('collapses a nested directory independently of its parent', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing(NESTED));
    render(<ExerciseDataFileList exerciseId={5} />);
    const inner = await screen.findByRole('button', { name: /^2025\/$/ });
    await userEvent.click(inner);
    expect(screen.queryByText('sales.csv')).toBeNull();
    // The parent stays open, with its own file still listed.
    expect(screen.getByText('readme.txt')).toBeInTheDocument();
    expect(screen.getByText('2025/')).toBeInTheDocument();
  });

  it('keeps notes on nested files', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing(NESTED));
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('One row per sale')).toBeInTheDocument();
  });

  it('puts a long listing inside a single scroll container', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      listing(Array.from({ length: 40 }, (_, i) => file(`f${i}.txt`))),
    );
    const { container } = render(<ExerciseDataFileList exerciseId={5} />);
    await screen.findByText('f0.txt');
    // Every row lives in the one scrollable body, so a listing taller than the
    // panel scrolls inside it instead of pushing the panel past the viewport.
    const body = container.querySelector('.data-file-list__body')!;
    expect(body.querySelectorAll('.data-file-list__row')).toHaveLength(40);
    // jsdom does not load the stylesheet, so the overflow rule is checked at source.
    const css = readFileSync(resolve(__dirname, '../styles/terminal.css'), 'utf-8');
    const rule = css.slice(css.indexOf('.data-file-list__body {'));
    expect(rule.slice(0, rule.indexOf('}'))).toMatch(/overflow-y:\s*auto/);
  });

  it('renders its own resize handle when the view supplies a height', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([ORDERS]));
    const onResize = vi.fn();
    const { container } = render(
      <ExerciseDataFileList exerciseId={5} height={150} onResize={onResize} />,
    );
    await screen.findByText('orders.csv');
    const handle = container.querySelector('.resize-handle--vertical')!;
    expect(handle).toBeInTheDocument();
    expect((container.querySelector('.data-file-list') as HTMLElement).style.height).toBe('150px');
  });

  it('omits the resize handle when the panel has nothing to show', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing([]));
    const { container } = render(
      <ExerciseDataFileList exerciseId={5} height={150} onResize={vi.fn()} />,
    );
    await waitFor(() => expect(container.querySelector('.data-file-list')).toBeNull());
    expect(container.querySelector('.resize-handle--vertical')).toBeNull();
  });

  it('lines file names up with sibling directory names', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(listing(NESTED));
    const { container } = render(<ExerciseDataFileList exerciseId={5} />);
    await screen.findByText('data/');
    // Both row kinds use the same label cell with a caret slot, so a file's name
    // starts at the same x as a directory's name at the same depth.
    for (const label of container.querySelectorAll('.data-file-list__label')) {
      expect(label.querySelector('.data-file-list__caret')).not.toBeNull();
    }
    const labelOf = (text: string) =>
      screen.getByText(text).closest('.data-file-list__label') as HTMLElement;
    // readme.txt and 2025/ are both depth 1 → same indent.
    expect(labelOf('readme.txt').style.paddingLeft).toBe(labelOf('2025/').style.paddingLeft);
  });
});
