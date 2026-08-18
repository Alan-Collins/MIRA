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

  it('shows an assessing indicator while assessment_status is running and hides it on done', () => {
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language={null} />);
    expect(screen.queryByText(/Assessing your responses/i)).not.toBeInTheDocument();

    inject({ type: 'assessment_status', conv_id: 'testout-1', state: 'running' } as ServerMessage);
    expect(screen.getByText(/Assessing your responses/i)).toBeInTheDocument();

    inject({ type: 'assessment_status', conv_id: 'testout-1', state: 'done' } as ServerMessage);
    expect(screen.queryByText(/Assessing your responses/i)).not.toBeInTheDocument();
  });

  it('ignores assessment_status for a different conversation', () => {
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language={null} />);
    inject({ type: 'assessment_status', conv_id: 'other', state: 'running' } as ServerMessage);
    expect(screen.queryByText(/Assessing your responses/i)).not.toBeInTheDocument();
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

describe('AssessorView — phone layout', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    mockSend.mockClear();
    window.matchMedia = vi.fn().mockReturnValue({
      matches: true,
      media: '(max-width: 700px)',
      addEventListener: () => {},
      removeEventListener: () => {},
    }) as unknown as typeof window.matchMedia;
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it('coding objectives show a Chat|Code|Terminal toggle, chat visible by default', () => {
    const { container } = render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Code' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Terminal' })).toBeInTheDocument();
    // Chat active by default: left (code/terminal) column hidden, chat shown.
    expect(container.querySelector('.left-col')!.classList.contains('hidden')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(false);
  });

  it('tapping Code hides the chat panel and shows the code column', async () => {
    const { container } = render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    await userEvent.click(screen.getByRole('button', { name: 'Code' }));
    const leftCol = container.querySelector('.left-col')!;
    expect(leftCol.classList.contains('hidden')).toBe(false);
    expect(leftCol.classList.contains('phone-code')).toBe(true);
    expect(container.querySelector('.chat-panel')!.classList.contains('hidden')).toBe(true);
  });

  it('chat-only objectives show no panel toggle', () => {
    render(<AssessorView convId="testout-1" objectiveLabel="Recursion" language={null} />);
    expect(screen.queryByRole('button', { name: 'Code' })).not.toBeInTheDocument();
  });
});

describe('AssessorView — chat attachments carry their own budgets', () => {
  it('sends the code as its own field, leaving the chat body as typed', async () => {
    const user = userEvent.setup();
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    inject({ type: 'code_update', filename: 'q.py', language: 'python', content: 'answer = 42' });
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'here is my approach{Enter}');

    const chat = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chat).toHaveLength(1);
    expect(chat[0][0].content).toBe('here is my approach');
    expect(chat[0][0].code).toBe('answer = 42');
    expect(chat[0][0].code_language).toBe('python');
  });

  it('sends pending run output as its own field', async () => {
    const user = userEvent.setup();
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    inject({ type: 'terminal_output', lines: [{ stream: 'stdout', text: 'it printed this' }] });
    mockSend.mockClear();

    await user.type(screen.getByPlaceholderText(/message/i), 'see the output{Enter}');

    const chat = mockSend.mock.calls.filter((c) => c[0].type === 'chat_message');
    expect(chat[0][0].terminal_output).toBe('it printed this');
    expect(chat[0][0].content).toBe('see the output');
  });

  it('refuses the turn and keeps the text when the code is over budget', async () => {
    const user = userEvent.setup();
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    inject({ type: 'code_update', filename: 'q.py', language: 'python', content: 'z'.repeat(3412) });
    mockSend.mockClear();

    const input = screen.getByPlaceholderText(/message/i);
    await user.type(input, 'ready for review{Enter}');

    expect(mockSend.mock.calls.filter((c) => c[0].type === 'chat_message')).toHaveLength(0);
    expect((input as HTMLTextAreaElement).value).toBe('ready for review');
    expect(screen.getByText(/3,412 characters/)).toBeInTheDocument();
  });

  it('shows a dial for the code share budget on coding objectives', () => {
    render(<AssessorView convId="testout-1" objectiveLabel="File IO" language="python" />);
    const dials = screen.getAllByRole('progressbar');
    expect(dials.some((d) => d.getAttribute('aria-valuemax') === '3000')).toBe(true);
  });
});
