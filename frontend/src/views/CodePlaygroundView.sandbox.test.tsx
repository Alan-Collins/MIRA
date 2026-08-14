import { describe, it, expect, vi, beforeAll, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';

// jsdom has no layout engine, so CodeMirror's measurement pass throws when we
// type into an editor. Stub the Range geometry it queries.
beforeAll(() => {
  const rect = () => ({ top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0, x: 0, y: 0, toJSON: () => {} });
  Range.prototype.getBoundingClientRect = rect as unknown as typeof Range.prototype.getBoundingClientRect;
  Range.prototype.getClientRects = (() => Object.assign([], { item: () => null })) as unknown as typeof Range.prototype.getClientRects;
});

const mockSend = vi.fn();
const mockOnOpen = (h: () => void) => { h(); return () => {}; };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, _onMessage: (msg: ServerMessage) => void) => ({
    status: 'connected',
    send: mockSend,
    onOpen: mockOnOpen,
  }),
}));

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));
vi.mock('../lib/auth', () => ({
  getToken: () => 'manager-token',
  getUsername: () => 'admin',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));
vi.mock('../lib/convId', () => ({
  getOrCreatePlaygroundConvId: () => Promise.resolve('playground-test-id'),
}));

import { CodePlaygroundView } from './CodePlaygroundView';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

/** Scratch files the fake backend currently holds, per test. */
let files: { filename: string; size_bytes: number }[] = [];
/** Every request the view made, so a test can assert on method and body. */
let requests: { url: string; init?: RequestInit }[] = [];

function jsonResponse(body: unknown, status = 200): Response {
  return { ok: status < 400, status, json: () => Promise.resolve(body) } as Response;
}

beforeEach(() => {
  mockSend.mockReset();
  localStorage.clear();
  files = [];
  requests = [];
  mockFetch.mockReset();
  mockFetch.mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    requests.push({ url, init });
    if (url.includes('/manager/runner-images/selectable')) {
      return Promise.resolve(jsonResponse({ images: [], builds_allowed: true, max_images: 10 }));
    }
    if (url.includes('/manager/playground/load-from-exercise/')) {
      files = [{ filename: 'from-exercise.csv', size_bytes: 12 }];
      return Promise.resolve(jsonResponse({ before_script: 'echo seeded > seed.txt', files }));
    }
    if (url.includes('/manager/playground/files')) {
      if (init?.method === 'POST') {
        const uploaded = (init.body as FormData).get('file') as File;
        files = [...files.filter((f) => f.filename !== uploaded.name), { filename: uploaded.name, size_bytes: uploaded.size }];
        return Promise.resolve(jsonResponse({ filename: uploaded.name, size_bytes: uploaded.size }, 201));
      }
      if (init?.method === 'DELETE') {
        const name = decodeURIComponent(url.split('/files/')[1]);
        files = files.filter((f) => f.filename !== name);
        return Promise.resolve(jsonResponse(null, 204));
      }
      return Promise.resolve(jsonResponse(files));
    }
    if (url.includes('/exercises?kind=')) {
      return Promise.resolve(jsonResponse([{ id: 7, kind: 'pair_coding', title: 'CSV drills' }]));
    }
    return Promise.resolve(jsonResponse({}));
  });
});

async function typeAndRun(user: ReturnType<typeof userEvent.setup>) {
  const editor = await screen.findByLabelText('code editor');
  await user.click(editor);
  await user.keyboard('print(1)');
  await user.click(screen.getByRole('button', { name: 'Run' }));
}

function lastRun() {
  return mockSend.mock.calls.map(([m]) => m).find((m) => m.type === 'run_code');
}

describe('CodePlaygroundView — sandbox setup script', () => {
  it('sends the setup script with a run', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);

    const script = await screen.findByLabelText('Sandbox setup script');
    await user.click(script);
    await user.keyboard('echo hi > seed.txt');
    await typeAndRun(user);

    await waitFor(() => expect(lastRun()?.code.before_script).toBe('echo hi > seed.txt'));
  });

  it('omits the setup script when it is empty', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);
    await screen.findByLabelText('Sandbox setup script');

    await typeAndRun(user);

    await waitFor(() => expect(lastRun()).toBeDefined());
    expect(lastRun()?.code.before_script).toBeUndefined();
  });

  it('restores the setup script written in an earlier session', async () => {
    localStorage.setItem('mira_playground_before_script', 'echo restored');
    render(<CodePlaygroundView />);

    const script = await screen.findByLabelText('Sandbox setup script');
    expect(script.textContent).toContain('echo restored');
  });
});

describe('CodePlaygroundView — mounted files', () => {
  it('lists the files already staged', async () => {
    files = [{ filename: 'data.csv', size_bytes: 2048 }];
    render(<CodePlaygroundView />);

    expect(await screen.findByText('data.csv')).toBeInTheDocument();
    expect(screen.getByText('2.0 KB')).toBeInTheDocument();
  });

  it('uploads a chosen file and shows it in the list', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);
    const input = await screen.findByLabelText('Upload a file');

    await user.upload(input, new File(['a,b\n1,2\n'], 'upload.csv', { type: 'text/csv' }));

    expect(await screen.findByText('upload.csv')).toBeInTheDocument();
  });

  it('creates a file from pasted text', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);

    await user.click(await screen.findByRole('button', { name: 'New file' }));
    await user.type(screen.getByLabelText('File name'), 'notes.txt');
    await user.type(screen.getByLabelText('File contents'), 'hello');
    await user.click(screen.getByRole('button', { name: 'Create' }));

    expect(await screen.findByText('notes.txt')).toBeInTheDocument();
    const upload = requests.find((r) => r.init?.method === 'POST' && r.url.endsWith('/manager/playground/files'));
    expect((upload?.init?.body as FormData).get('file')).toBeInstanceOf(File);
  });

  it('deletes a file', async () => {
    const user = userEvent.setup();
    files = [{ filename: 'data.csv', size_bytes: 10 }];
    render(<CodePlaygroundView />);
    const row = (await screen.findByText('data.csv')).closest('li') as HTMLElement;

    await user.click(within(row).getByRole('button', { name: 'Remove data.csv' }));

    await waitFor(() => expect(screen.queryByText('data.csv')).not.toBeInTheDocument());
    expect(requests.some((r) => r.init?.method === 'DELETE' && r.url.includes('data.csv'))).toBe(true);
  });

  it('loads an exercise\'s files and setup script', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);

    await user.click(await screen.findByRole('button', { name: 'Load from exercise' }));
    await user.selectOptions(await screen.findByLabelText('Exercise'), '7');
    await user.click(screen.getByRole('button', { name: 'Load' }));

    expect(await screen.findByText('from-exercise.csv')).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByLabelText('Sandbox setup script').textContent).toContain('echo seeded > seed.txt'),
    );
  });
});

describe('CodePlaygroundView — sandbox limits', () => {
  it('sends the memory limit and timeout with a run', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);

    await user.type(await screen.findByLabelText('Memory limit (MB)'), '512');
    await user.type(screen.getByLabelText('Timeout (s)'), '30');
    await typeAndRun(user);

    await waitFor(() => expect(lastRun()?.code.mem_limit_mb).toBe(512));
    expect(lastRun()?.code.timeout_s).toBe(30);
  });

  it('omits the limits when left blank, so the defaults apply', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);
    await screen.findByLabelText('Memory limit (MB)');

    await typeAndRun(user);

    await waitFor(() => expect(lastRun()).toBeDefined());
    expect(lastRun()?.code.mem_limit_mb).toBeUndefined();
    expect(lastRun()?.code.timeout_s).toBeUndefined();
  });

  it('restores limits chosen in an earlier session', async () => {
    localStorage.setItem('mira_playground_mem_limit_mb', '256');
    localStorage.setItem('mira_playground_timeout_s', '45');
    render(<CodePlaygroundView />);

    expect(await screen.findByLabelText('Memory limit (MB)')).toHaveValue(256);
    expect(screen.getByLabelText('Timeout (s)')).toHaveValue(45);
  });
});
