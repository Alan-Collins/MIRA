import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { AidevState, ServerMessage } from '../lib/protocol';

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
  getOrCreateConvId: () => 'aidev-test-id',
  freshConvId: () => 'aidev-test-id-fresh',
  exerciseWasUpdatedSinceLastSession: () => false,
  getOrCreateMentorConvIdForParent: () => Promise.resolve('mentor-test-id'),
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'testuser',
  getUserRole: () => 'user',
  authedFetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve({ files: [] }) }),
}));

const mockFetch = vi.fn(() =>
  Promise.resolve({ ok: true, json: () => Promise.resolve({ files: [] }) }),
);
vi.stubGlobal('fetch', mockFetch);

beforeEach(() => {
  mockSend.mockClear();
  vi.stubGlobal('fetch', mockFetch);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.stubGlobal('fetch', mockFetch);
});

const CONV_ID = 'aidev-test-id';

const ROUTE_STATE = {
  exerciseId: 1,
  convId: CONV_ID,
  exercise: {
    id: 1,
    kind: 'ai_assisted_dev',
    title: 'Sequence stats',
    updated_at: '2024-01-01T00:00:00',
    allow_student_reset: true,
    description: 'Count sequences.',
  },
};

function state(overrides: Partial<AidevState> = {}): AidevState {
  return {
    type: 'aidev_state',
    conv_id: CONV_ID,
    invocation_contract: 'seqstat <file>',
    help_text: null,
    tool_exists: false,
    submissions_used: 0,
    submission_limit: 3,
    checks_total: 0,
    checks_failed: 0,
    submitted: false,
    complete: false,
    revealed: [],
    decisions: [],
    missed_first_time: [],
    ...overrides,
  };
}

async function renderView() {
  const { AiAssistedDevView } = await import('./AiAssistedDevView');
  render(<AiAssistedDevView routeState={ROUTE_STATE} />);
}

function push(msg: ServerMessage) {
  act(() => { capturedOnMessage(msg); });
}

describe('AiAssistedDevView', () => {
  it('sends the typed message with no code or terminal rider attached', async () => {
    // The defining rule of this exercise: everything the AI learns, the
    // student typed on purpose. Every other coding view attaches the editor
    // contents and pending output automatically.
    await renderView();
    push({
      type: 'terminal_output',
      lines: [{ stream: 'stdout', text: 'TERMINAL_MARKER' }],
    } as ServerMessage);
    push({ type: 'code_update', filename: 'probe.sh', language: 'bash', content: 'PROBE_MARKER' } as ServerMessage);

    const input = screen.getByPlaceholderText(/type/i);
    await userEvent.type(input, 'Does it handle blanks?');
    await userEvent.keyboard('{Enter}');

    const sent = mockSend.mock.calls.map(c => JSON.stringify(c[0])).join('\n');
    expect(sent).toContain('Does it handle blanks?');
    expect(sent).not.toContain('PROBE_MARKER');
    expect(sent).not.toContain('TERMINAL_MARKER');
    expect(sent).not.toContain('[CODE CHANGE]');
    expect(sent).not.toContain('[TERMINAL OUTPUT]');
  });

  it('shows the captured help text when the surface is expanded', async () => {
    await renderView();
    push(state({ tool_exists: true, help_text: 'usage: seqstat <file>' }));
    await userEvent.click(screen.getByRole('button', { name: /the tool/i }));
    expect(screen.getByText('usage: seqstat <file>')).toBeInTheDocument();
  });

  it('tells the student the tool does not exist yet', async () => {
    await renderView();
    push(state({ tool_exists: false }));
    await userEvent.click(screen.getByRole('button', { name: /the tool/i }));
    expect(screen.getByText(/hasn't written the tool yet/i)).toBeInTheDocument();
  });

  it('turns the AI interface-change marker into a readable notice', async () => {
    await renderView();
    push({ type: 'system', content: '[INTERFACE CHANGED]', retryable: false } as ServerMessage);
    expect(screen.getByText(/changed the tool/i)).toBeInTheDocument();
    expect(screen.queryByText('[INTERFACE CHANGED]')).not.toBeInTheDocument();
  });

  it('reports counts after a failed submission without naming the checks', async () => {
    await renderView();
    push(state({ tool_exists: true, submitted: true, checks_total: 7, checks_failed: 3 }));
    expect(screen.getByText(/3 of 7 checks failed/i)).toBeInTheDocument();
  });

  it('offers reveal only while failing checks remain unrevealed', async () => {
    await renderView();
    push(state({
      tool_exists: true, submitted: true, checks_total: 2, checks_failed: 1,
      revealed: [{ check_uid: 'hc_1', label: 'empty file', message: 'expected 0' }],
    }));
    expect(screen.queryByRole('button', { name: /reveal a failing check/i })).not.toBeInTheDocument();
    expect(screen.getByText('empty file')).toBeInTheDocument();
  });

  it('disables submitting once the budget is spent', async () => {
    await renderView();
    push(state({ tool_exists: true, submissions_used: 3, submission_limit: 3 }));
    expect(screen.getByRole('button', { name: /submit for checking/i })).toBeDisabled();
  });

  it('describes an unlimited budget rather than showing a count', async () => {
    await renderView();
    push(state({ tool_exists: true, submission_limit: 0, submissions_used: 4 }));
    expect(screen.getByText(/unlimited submissions/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /submit for checking/i })).toBeEnabled();
  });

  it('names what the first submission missed', async () => {
    // Semantically diffing the probe script against the checks is not
    // computable; what was still wrong when the student first said "done" is,
    // and it is the same question.
    await renderView();
    push(state({
      tool_exists: true, submitted: true, checks_total: 3, checks_failed: 0,
      complete: true, missed_first_time: ['blank lines', 'lowercase bases'],
    }));
    expect(screen.getByText(/what your testing missed/i)).toBeInTheDocument();
    expect(screen.getByText('blank lines')).toBeInTheDocument();
    expect(screen.getByText('lowercase bases')).toBeInTheDocument();
  });

  it('credits a first submission that passed everything', async () => {
    await renderView();
    push(state({
      tool_exists: true, submitted: true, checks_total: 3, checks_failed: 0,
      complete: true, missed_first_time: [],
    }));
    expect(screen.getByText(/your own testing had already caught everything/i)).toBeInTheDocument();
  });

  it('shows the decision debrief only once complete', async () => {
    await renderView();
    const decisions = [
      { point_uid: 'dp_1', text: 'What about blank lines?', reading: 'counted them', pinned_by_student: false },
    ];
    push(state({ tool_exists: true, submitted: true, checks_total: 3, checks_failed: 1, decisions: [] }));
    expect(screen.queryByText(/what your brief left open/i)).not.toBeInTheDocument();

    push(state({ tool_exists: true, submitted: true, checks_total: 3, checks_failed: 0, complete: true, decisions }));
    expect(screen.getByText(/what your brief left open/i)).toBeInTheDocument();
    expect(screen.getByText('What about blank lines?')).toBeInTheDocument();
    expect(screen.getByText('AI decided')).toBeInTheDocument();
  });
});
