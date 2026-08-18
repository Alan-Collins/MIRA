import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { PredictRunState, ServerMessage } from '../lib/protocol';
import { makeHistorySnapshot } from '../test/fixtures';
import { PredictRunView } from './PredictRunView';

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
  getOrCreateConvId: () => 'predict-run-test-id',
  freshConvId: () => 'predict-run-test-id-fresh',
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'testuser',
  getUserRole: () => 'user',
  // Real enough for the ui-state lookups behind the intro/About windows: it goes
  // through the stubbed global fetch, so a test that leaves fetch unconfigured
  // gets a rejected lookup and neither window opens.
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const mockFetch = vi.fn();

beforeAll(() => {
  global.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

beforeEach(() => {
  vi.stubGlobal('fetch', mockFetch);
  mockSend.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const CONV = 'predict-run-test-id';
const MOCK_EXERCISE = {
  id: 7, kind: 'predict_run', title: 'Trace These', description: 'Predict each snippet.',
  allow_student_reset: true, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

function state(over: Partial<PredictRunState> = {}): PredictRunState {
  return {
    type: 'predict_run_state',
    conv_id: CONV,
    items: [
      { item_uid: 'i1', language: 'python', code: 'print(2 + 2)', question: 'What prints?' },
      { item_uid: 'i2', language: 'python', code: 'print([1, 2][0])', question: '' },
    ],
    predicted_uids: [],
    ran_uids: [],
    current_uid: 'i1',
    complete: false,
    ...over,
  };
}

function renderView() {
  return render(<PredictRunView routeState={{ exerciseId: 7, convId: CONV, exercise: MOCK_EXERCISE }} />);
}

describe('PredictRunView — deterministic predict-then-run gate', () => {
  it('shows the prediction form and no Run button before predicting', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state());
    });
    expect(screen.getByText(/Snippet 1 of 2 — predict before you run/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
  });

  it('sends a tagged [PREDICTION item-N] message on submit', async () => {
    const user = userEvent.setup();
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state());
    });
    await user.type(screen.getByLabelText(/your prediction/i), 'it prints 4');
    await user.click(screen.getByRole('button', { name: /submit prediction/i }));
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'chat_message', conv_id: CONV, content: '[PREDICTION item-i1] it prints 4' })
    );
  });

  it('unlocks Run once the current item is predicted, and runs the stored snippet', async () => {
    const user = userEvent.setup();
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state({ predicted_uids: ['i1'] }));
    });
    // Prediction form gone, Run present.
    expect(screen.queryByRole('button', { name: /submit prediction/i })).not.toBeInTheDocument();
    const run = screen.getByRole('button', { name: /^run$/i });
    await user.click(run);
    expect(mockSend).toHaveBeenCalledWith(
      expect.objectContaining({ type: 'run_code', conv_id: CONV, code: expect.objectContaining({ content: 'print(2 + 2)' }) })
    );
  });

  it('shows the next snippet form once the server advances', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state({ predicted_uids: ['i1'], ran_uids: ['i1'], current_uid: 'i2' }));
    });
    expect(screen.getByText(/Snippet 2 of 2 — predict before you run/i)).toBeInTheDocument();
  });

  it('shows completion, and no prediction form, when every snippet is revealed', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state({
        predicted_uids: ['i1', 'i2'], ran_uids: ['i1', 'i2'], current_uid: 'i2', complete: true,
      }));
      capturedOnMessage({ type: 'chat_done', conv_id: CONV, ts: 't' } as ServerMessage);
    });
    expect(screen.getByText(/worked through every snippet/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /submit prediction/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /next snippet/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
  });
});

describe('PredictRunView — the reveal opens a discussion rather than ending the item', () => {
  const revealed = () =>
    state({ predicted_uids: ['i1'], ran_uids: ['i1'], current_uid: 'i1' });

  it('does not re-show the prediction form on the revealed snippet', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(revealed());
      capturedOnMessage({ type: 'chat_done', conv_id: CONV, ts: 't' } as ServerMessage);
    });
    // The old bug: the run advanced current_uid, so the student was asked to
    // predict snippet 2 while the coach was still asking about snippet 1.
    expect(screen.queryByRole('button', { name: /submit prediction/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Snippet 1 of 2 — revealed/i)).toBeInTheDocument();
  });

  it('hides Run once the snippet has been revealed', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(revealed());
      capturedOnMessage({ type: 'chat_done', conv_id: CONV, ts: 't' } as ServerMessage);
    });
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
  });

  it('withholds Next until the coach has finished its post-reveal turn', async () => {
    const user = userEvent.setup();
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state({ predicted_uids: ['i1'] }));
    });
    // Pressing Run puts the coach on the hook for a reconciliation turn, so Next
    // must not appear alongside the reveal — that is what invited the student to
    // move on before the question about this snippet had even arrived.
    await user.click(screen.getByRole('button', { name: /^run$/i }));
    act(() => {
      capturedOnMessage(revealed());
      capturedOnMessage({ type: 'chat_chunk', conv_id: CONV, sender: 'Prediction Coach', delta: 'You expected…' } as ServerMessage);
    });
    expect(screen.queryByRole('button', { name: /next snippet/i })).not.toBeInTheDocument();

    act(() => {
      capturedOnMessage({ type: 'chat_done', conv_id: CONV, ts: 't' } as ServerMessage);
    });
    expect(screen.getByRole('button', { name: /next snippet/i })).toBeInTheDocument();
  });

  it('sends predict_run_next when the student presses Next', async () => {
    const user = userEvent.setup();
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(revealed());
      capturedOnMessage({ type: 'chat_done', conv_id: CONV, ts: 't' } as ServerMessage);
    });
    await user.click(screen.getByRole('button', { name: /next snippet/i }));
    expect(mockSend).toHaveBeenCalledWith({ type: 'predict_run_next', conv_id: CONV });
  });

  it('keeps the [NEXT item-N] breadcrumb out of the chat log', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, [
        { role: 'user', content: '[PREDICTION item-i1] it prints 4', ts: 't1' },
        { role: 'user', content: '[RUN OUTPUT item-i1]\n4', ts: 't2' },
        { role: 'user', content: '[NEXT item-i1] The student has finished with this snippet and moved on to the next one.', ts: 't3' },
      ]));
      capturedOnMessage(state({ predicted_uids: ['i1'], ran_uids: ['i1'], current_uid: 'i2' }));
    });
    expect(screen.getByText(/it prints 4/)).toBeInTheDocument();
    expect(screen.queryByText(/finished with this snippet/i)).not.toBeInTheDocument();
  });
});


describe('PredictRunView — About opens itself on a first visit', () => {
  function respondWithUiState(state: Record<string, string>) {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).startsWith('/me/ui-state/')) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) });
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ state }) });
    });
  }

  beforeEach(() => {
    mockFetch.mockReset();
    sessionStorage.clear();
  });

  it('shows the description unprompted once the kind intro has been met', async () => {
    respondWithUiState({ 'kind-intro:predict_run': 'seen' });
    renderView();

    const dialog = await screen.findByRole('dialog', { name: 'Exercise' });
    expect(dialog).toHaveTextContent('Predict each snippet.');
  });

  it('records the exercise against the student so a later visit stays shut', async () => {
    respondWithUiState({ 'kind-intro:predict_run': 'seen' });
    renderView();
    await screen.findByRole('dialog', { name: 'Exercise' });

    await waitFor(() => {
      const put = mockFetch.mock.calls.find((c) => String(c[0]).startsWith('/me/ui-state/'));
      expect(put?.[0]).toBe('/me/ui-state/exercise-about%3A7');
    });
  });

  it('stays shut on a later visit to the same exercise', async () => {
    respondWithUiState({ 'kind-intro:predict_run': 'seen', 'exercise-about:7': 'seen' });
    renderView();

    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'About' })).toBeInTheDocument();
  });

  it('waits for the kind intro: only the intro is up on a first-ever session', async () => {
    respondWithUiState({});
    renderView();

    const intro = await screen.findByRole('dialog');
    expect(intro).toHaveAccessibleName(/predict/i);
    expect(screen.queryByRole('dialog', { name: 'Exercise' })).toBeNull();
  });

  it('opens the About window once the kind intro is dismissed', async () => {
    respondWithUiState({});
    const user = userEvent.setup();
    renderView();
    await screen.findByRole('dialog');

    await user.click(screen.getByRole('button', { name: 'Close' }));

    const dialog = await screen.findByRole('dialog', { name: 'Exercise' });
    expect(dialog).toHaveTextContent('Predict each snippet.');
  });
});
