import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import { makeTerminalOutput } from '../test/fixtures';

// jsdom has no layout engine, so CodeMirror's measurement pass throws when we
// type into the editor. Stub the Range geometry it queries (standard
// CodeMirror-in-jsdom workaround) so typing exercises the real editor cleanly.
beforeAll(() => {
  const rect = () => ({ top: 0, left: 0, bottom: 0, right: 0, width: 0, height: 0, x: 0, y: 0, toJSON: () => {} });
  Range.prototype.getBoundingClientRect = rect as unknown as typeof Range.prototype.getBoundingClientRect;
  Range.prototype.getClientRects = (() => Object.assign([], { item: () => null })) as unknown as typeof Range.prototype.getClientRects;
});

let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockOnOpen = (h: () => void) => { h(); return () => {}; };

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: 'connected', send: mockSend, onOpen: mockOnOpen };
  },
}));

vi.mock('../lib/convId', () => ({
  getOrCreatePlaygroundConvId: () => Promise.resolve('playground-test-id'),
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'manager1',
  getUserRole: () => 'manager',
}));

function injectMessage(msg: ServerMessage) {
  act(() => capturedOnMessage(msg));
}

async function renderView() {
  const { CodePlaygroundView } = await import('./CodePlaygroundView');
  const result = render(<CodePlaygroundView />);
  await waitFor(() => screen.getByRole('textbox', { name: /code/i }));
  return result;
}

beforeEach(() => {
  mockSend.mockClear();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe('CodePlaygroundView', () => {
  it('joins the resolved playground conversation on open', async () => {
    await renderView();
    await waitFor(() => {
      expect(mockSend).toHaveBeenCalledWith(
        expect.objectContaining({ type: 'join', conv_id: 'playground-test-id', is_popup: false }),
      );
    });
  });

  it('sends run_code with the selected language and typed code', async () => {
    const user = userEvent.setup();
    await renderView();
    await waitFor(() => expect(mockSend).toHaveBeenCalled());
    mockSend.mockClear();

    const editor = screen.getByRole('textbox', { name: /code/i });
    await user.click(editor);
    await user.type(editor, 'print(1)');

    await user.selectOptions(screen.getByRole('combobox', { name: /language/i }), 'python');
    await user.click(screen.getByRole('button', { name: /^run$/i }));

    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'run_code',
        conv_id: 'playground-test-id',
        code: expect.objectContaining({ language: 'python', content: 'print(1)' }),
      }),
    );
  });

  it('renders terminal output pushed from the server', async () => {
    await renderView();
    injectMessage(makeTerminalOutput([{ stream: 'stdout', text: 'hello world' }]));
    await waitFor(() => expect(screen.getByText(/hello world/)).toBeInTheDocument());
  });

  it('does not send run_code when the editor is empty', async () => {
    const user = userEvent.setup();
    await renderView();
    await waitFor(() => expect(mockSend).toHaveBeenCalled());
    mockSend.mockClear();

    await user.click(screen.getByRole('button', { name: /^run$/i }));
    expect(mockSend).not.toHaveBeenCalled();
  });
});
