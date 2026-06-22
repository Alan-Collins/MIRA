import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import { AssessorView } from './AssessorView';

let capturedOnMessage: (msg: ServerMessage) => void = () => {};
const mockSend = vi.fn();
const mockOnOpen = vi.fn((h: () => void) => { h(); return () => {}; });

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: (_url: string, onMessage: (msg: ServerMessage) => void) => {
    capturedOnMessage = onMessage;
    return { status: 'connected', send: mockSend, onOpen: mockOnOpen };
  },
}));

vi.mock('../lib/auth', () => ({ getToken: () => 'test-token' }));
const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

function inject(msg: ServerMessage) {
  act(() => capturedOnMessage(msg));
}

beforeEach(() => {
  mockSend.mockClear();
  mockNavigate.mockClear();
});

describe('AssessorView', () => {
  it('shows the objective banner and joins the conversation', () => {
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language={null} />);
    expect(screen.getByText(/Test-out assessment:/)).toBeInTheDocument();
    expect(screen.getByText('File IO')).toBeInTheDocument();
    const joins = mockSend.mock.calls.filter((c) => c[0].type === 'join');
    expect(joins.length).toBeGreaterThanOrEqual(1);
    expect(joins[0][0].conv_id).toBe('testout-1');
  });

  it('chat-only objectives (no language) show no Run button', () => {
    render(<AssessorView convId="testout-1" objectiveLabel="Recursion" language={null} />);
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
  });

  it('coding objectives expose a Run button that sends run_code with the derived language', async () => {
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    // Seed editor content via a code_update from the server.
    inject({ type: 'code_update', filename: 'solution.py', language: 'python', content: 'print(1)' } as ServerMessage);

    await userEvent.click(screen.getByRole('button', { name: /^run$/i }));

    const runs = mockSend.mock.calls.filter((c) => c[0].type === 'run_code');
    expect(runs).toHaveLength(1);
    expect(runs[0][0]).toMatchObject({
      type: 'run_code',
      conv_id: 'testout-1',
      code: { language: 'python', content: 'print(1)', args: '' },
    });
  });
});
