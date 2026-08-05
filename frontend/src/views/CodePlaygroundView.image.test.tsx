import { describe, it, expect, vi, beforeAll, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';

// jsdom has no layout engine, so CodeMirror's measurement pass throws when we
// type into the editor. Stub the Range geometry it queries (the standard
// CodeMirror-in-jsdom workaround) so typing exercises the real editor cleanly.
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

const SELECTABLE = {
  images: [
    {
      id: 1, slug: 'default', title: 'Default (Python 3.12 + Bash)', description: '',
      packages: [], tag: 'mira-runner:1', status: 'ready', default_mem_limit_mb: null,
      is_builtin: true, built_at: null, size_bytes: null,
    },
    {
      id: 2, slug: 'pandas-lab', title: 'Pandas Lab', description: 'pandas',
      packages: ['pandas'], tag: 'mira-runner-pandas-lab:1', status: 'ready',
      default_mem_limit_mb: 512, is_builtin: false, built_at: null, size_bytes: null,
    },
  ],
  builds_allowed: true,
  max_images: 10,
};

beforeEach(() => {
  mockSend.mockReset();
  mockFetch.mockReset();
  mockFetch.mockImplementation(() =>
    Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(SELECTABLE) } as Response)
  );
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

describe('CodePlaygroundView — image selection', () => {
  it('offers the deployment images', async () => {
    render(<CodePlaygroundView />);
    expect(await screen.findByRole('option', { name: /Pandas Lab/ })).toBeInTheDocument();
  });

  it('sends the selected image slug with a run', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);
    await screen.findByRole('option', { name: /Pandas Lab/ });

    await user.selectOptions(screen.getByLabelText('Runner image'), 'pandas-lab');
    await typeAndRun(user);

    await waitFor(() => expect(lastRun()?.code.image_slug).toBe('pandas-lab'));
  });

  it('omits the slug when the default image is selected', async () => {
    const user = userEvent.setup();
    render(<CodePlaygroundView />);
    await screen.findByRole('option', { name: /Pandas Lab/ });

    await typeAndRun(user);

    await waitFor(() => expect(lastRun()).toBeDefined());
    expect(lastRun()?.code.image_slug).toBeUndefined();
  });

  it('still runs when the image list cannot be loaded', async () => {
    // The playground's job is to prove the sandbox works; a failed image fetch
    // must not take the Run button down with it.
    const user = userEvent.setup();
    mockFetch.mockImplementation(() =>
      Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) } as Response)
    );
    render(<CodePlaygroundView />);

    await typeAndRun(user);

    await waitFor(() => expect(lastRun()).toBeDefined());
  });
});
