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
    decisions_open: null,
    decisions_total: null,
    revealed_hints: [],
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

  // First users could not tell what language the code panel was in, or what
  // they were meant to put in it. Both answers now live in the panel itself.
  it('names the language on the code panel', async () => {
    await renderView();
    expect(screen.getByText(/test script — bash/i)).toBeInTheDocument();
  });

  it('seeds the empty probe with the contract, so there is something to run', async () => {
    await renderView();
    push(state({ invocation_contract: 'seqstat <file>' }));
    const editor = screen.getByRole('textbox', { name: /code editor/i });
    expect(editor).toHaveTextContent('seqstat <file>');
    expect(editor).toHaveTextContent(/shown to the AI/i);
  });

  it('does not overwrite a probe restored from the session', async () => {
    await renderView();
    push({
      type: 'history_snapshot',
      conv_id: CONV_ID,
      messages: [],
      code_history: [{ language: 'bash', content: 'seqstat mine.fa', ts: '2024-01-01T00:00:00' }],
    } as unknown as ServerMessage);
    push(state({ invocation_contract: 'seqstat <file>' }));
    const editor = screen.getByRole('textbox', { name: /code editor/i });
    expect(editor).toHaveTextContent('seqstat mine.fa');
    expect(editor).not.toHaveTextContent(/shown to the AI/i);
  });

  it('seeds only once, so an emptied probe stays empty', async () => {
    // State frames arrive on every turn. A student who cleared the panel to
    // start a fresh experiment must not find the seed back in it.
    await renderView();
    push(state({ invocation_contract: 'seqstat <file>' }));
    push({ type: 'code_update', filename: 'probe.sh', language: 'bash', content: '' } as ServerMessage);
    push(state({ invocation_contract: 'seqstat <file>', tool_exists: true }));
    const editor = screen.getByRole('textbox', { name: /code editor/i });
    expect(editor).not.toHaveTextContent(/shown to the AI/i);
  });

  // The panel is collapsed by default to leave the chat room, which meant a
  // student had no reason to suspect it held anything.
  it('opens the tool panel by itself when the tool first exists', async () => {
    await renderView();
    push(state({ tool_exists: false }));
    expect(screen.queryByText(/output of/i)).not.toBeInTheDocument();
    push(state({ tool_exists: true, help_text: 'usage: seqstat <file>' }));
    expect(screen.getByText('usage: seqstat <file>')).toBeInTheDocument();
  });

  it('leaves the tool panel alone once the student has closed it', async () => {
    await renderView();
    push(state({ tool_exists: true, help_text: 'usage: seqstat <file>' }));
    await userEvent.click(screen.getByRole('button', { name: /the tool/i }));
    push(state({ tool_exists: true, help_text: 'usage: seqstat <file> [--min N]' }));
    expect(screen.queryByText(/usage: seqstat/)).not.toBeInTheDocument();
  });

  it('shows the captured help text when the surface is expanded', async () => {
    await renderView();
    push(state({ tool_exists: true, help_text: 'usage: seqstat <file>' }));
    // The first tool auto-opens the panel; close and reopen it by hand.
    await userEvent.click(screen.getByRole('button', { name: /the tool/i }));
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

  // Checks answer "is the tool right". They cannot answer "what have you still
  // not told it" — and for decision points that compose into one output, no
  // arrangement of checks can. This is the second half of a submission's
  // verdict, and it comes from the persona's own decision log.
  it('reports how many decisions the brief still leaves open', async () => {
    await renderView();
    push(state({
      tool_exists: true, submitted: true, checks_total: 2, checks_failed: 1,
      decisions_open: 4, decisions_total: 6,
    }));
    expect(screen.getByText(/4 of 6 decisions/i)).toBeInTheDocument();
  });

  it('says nothing about decisions before a submission has been spent', async () => {
    await renderView();
    push(state({ tool_exists: true, decisions_open: null, decisions_total: null }));
    expect(screen.queryByText(/decisions/i)).not.toBeInTheDocument();
  });

  it('buys one hint at a time, and shows the hint rather than the decision', async () => {
    await renderView();
    push(state({
      tool_exists: true, submitted: true, checks_total: 2, checks_failed: 1,
      decisions_open: 2, decisions_total: 3,
    }));
    await userEvent.click(screen.getByRole('button', { name: /hint/i }));
    const sent = mockSend.mock.calls.map(c => JSON.stringify(c[0])).join('\n');
    expect(sent).toContain('"type":"aidev_reveal"');
    expect(sent).toContain('"target":"decision"');

    push(state({
      tool_exists: true, submitted: true, checks_total: 2, checks_failed: 1,
      decisions_open: 2, decisions_total: 3,
      revealed_hints: [{ point_uid: 'dp_case', hint: 'Files disagree about case.' }],
    }));
    expect(screen.getByText('Files disagree about case.')).toBeInTheDocument();
  });

  it('stops offering hints once every open decision has been bought', async () => {
    await renderView();
    push(state({
      tool_exists: true, submitted: true, checks_total: 2, checks_failed: 1,
      decisions_open: 1, decisions_total: 3,
      revealed_hints: [{ point_uid: 'dp_case', hint: 'Files disagree about case.' }],
    }));
    expect(screen.queryByRole('button', { name: /hint/i })).not.toBeInTheDocument();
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
  it('will not fire a second run while the first is still going', async () => {
    // Running is not a message to the persona, but both frames used to share
    // one per-user timer, so an impatient double-click came back as "wait
    // before sending another message" in the chat panel.
    await renderView();
    push({ type: 'code_update', filename: 'probe.sh', language: 'bash', content: 'ls' } as ServerMessage);

    const run = screen.getByRole('button', { name: /^run$/i });
    await userEvent.click(run);
    expect(run).toBeDisabled();

    await userEvent.click(run);
    const runs = mockSend.mock.calls.filter(c => (c[0] as { type: string }).type === 'run_code');
    expect(runs).toHaveLength(1);

    // Terminal output is the run reporting back; the button comes alive again.
    push({ type: 'terminal_output', lines: [{ stream: 'stdout', text: 'done' }] } as ServerMessage);
    expect(screen.getByRole('button', { name: /^run$/i })).toBeEnabled();
  });

  it('re-enables Run when the run fails instead of printing', async () => {
    // A failed setup script or a busy runner answers with a system notice and
    // no terminal output — the gate has to open on that too.
    await renderView();
    push({ type: 'code_update', filename: 'probe.sh', language: 'bash', content: 'ls' } as ServerMessage);
    await userEvent.click(screen.getByRole('button', { name: /^run$/i }));
    expect(screen.getByRole('button', { name: /^run$/i })).toBeDisabled();

    push({ type: 'system', content: 'The code runner is currently busy.', retryable: false } as ServerMessage);
    expect(screen.getByRole('button', { name: /^run$/i })).toBeEnabled();
  });

  // The persona's reply streams `response_message` out of the JSON prefix while
  // the `code` field is still being generated, so a finished-looking bubble sits
  // on screen for seconds while the tool on disk is still the previous one. A
  // probe fired in that window silently tests the old build and reads as a
  // phantom bug.
  it('will not run a probe against the old tool while the AI is still writing', async () => {
    await renderView();
    push({ type: 'code_update', filename: 'probe.sh', language: 'bash', content: 'ls' } as ServerMessage);

    await userEvent.type(screen.getByPlaceholderText(/type/i), 'Add a --verbose flag');
    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('button', { name: /^run$/i })).toBeDisabled();

    // The whole message text arriving is not the turn ending — the code field
    // is generated after it.
    push({ type: 'chat_chunk', conv_id: CONV_ID, sender: 'AI Coder', delta: 'Added it.' } as ServerMessage);
    expect(screen.getByRole('button', { name: /^run$/i })).toBeDisabled();

    push({ type: 'chat_done', conv_id: CONV_ID, ts: '2024-01-01T00:00:01' } as ServerMessage);
    expect(screen.getByRole('button', { name: /^run$/i })).toBeEnabled();
  });

  it('will not spend a submission while the AI is still writing', async () => {
    // Worse than a stale probe: the checks run against the previous tool and
    // the budget is spent all the same.
    await renderView();
    push(state({ tool_exists: true }));

    await userEvent.type(screen.getByPlaceholderText(/type/i), 'Fix the strand check');
    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('button', { name: /submit for checking/i })).toBeDisabled();

    push({ type: 'chat_done', conv_id: CONV_ID, ts: '2024-01-01T00:00:01' } as ServerMessage);
    expect(screen.getByRole('button', { name: /submit for checking/i })).toBeEnabled();
  });

  it('will not spend a second submission while the first is still checking', async () => {
    // The checks are a sandbox run: seconds of nothing on screen, during which
    // an impatient second click would spend another submission on the same
    // build.
    await renderView();
    push(state({ tool_exists: true }));

    await userEvent.click(screen.getByRole('button', { name: /submit for checking/i }));
    // Greyed out is not enough on its own — the button says what it is doing.
    expect(screen.getByRole('button', { name: /^checking…$/i })).toBeDisabled();

    await userEvent.click(screen.getByRole('button', { name: /checking/i }));
    const submits = mockSend.mock.calls.filter(c => (c[0] as { type: string }).type === 'aidev_submit');
    expect(submits).toHaveLength(1);

    // The verdict arriving as fresh state is the check reporting back.
    push(state({ tool_exists: true, submitted: true, submissions_used: 1, checks_total: 3, checks_failed: 1 }));
    expect(screen.getByRole('button', { name: /submit for checking/i })).toBeEnabled();
  });

  it('re-enables Submit when the submission answers with a notice', async () => {
    // A refusal the client could not predict (an owner check, a runner that
    // never got there) must not leave the button dead for the session.
    await renderView();
    push(state({ tool_exists: true }));

    await userEvent.click(screen.getByRole('button', { name: /submit for checking/i }));
    expect(screen.getByRole('button', { name: /checking/i })).toBeDisabled();

    push({ type: 'system', content: 'The code runner is currently busy.', retryable: false } as ServerMessage);
    expect(screen.getByRole('button', { name: /submit for checking/i })).toBeEnabled();
  });

  it('releases the turn gate on a reply that never streamed', async () => {
    // A short reply can arrive as one chat_message with no ChatDone behind it,
    // and an errored turn answers with a system notice. Either way the buttons
    // have to come back — a permanently dead Run is worse than a stale one.
    await renderView();
    push({ type: 'code_update', filename: 'probe.sh', language: 'bash', content: 'ls' } as ServerMessage);

    await userEvent.type(screen.getByPlaceholderText(/type/i), 'What does it do with an empty file?');
    await userEvent.keyboard('{Enter}');
    expect(screen.getByRole('button', { name: /^run$/i })).toBeDisabled();

    push({ type: 'chat_message', conv_id: CONV_ID, sender: 'AI Coder', content: 'It writes nothing.' } as ServerMessage);
    expect(screen.getByRole('button', { name: /^run$/i })).toBeEnabled();
  });

  it('words a throttled run as a run, not a message', async () => {
    await renderView();
    push({ type: 'rate_limited', reason: 'too_fast_run', retry_after_seconds: 1 } as ServerMessage);
    expect(screen.getByText(/before running again/i)).toBeInTheDocument();
    expect(screen.queryByText(/sending another message/i)).not.toBeInTheDocument();
  });
});
