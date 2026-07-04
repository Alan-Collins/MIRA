import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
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

  it('advances to the next snippet after a run and shows completion when done', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot(CONV, []));
      capturedOnMessage(state({ predicted_uids: ['i1'], ran_uids: ['i1'], current_uid: 'i2' }));
    });
    expect(screen.getByText(/Snippet 2 of 2 — predict before you run/i)).toBeInTheDocument();

    act(() => {
      capturedOnMessage(state({ predicted_uids: ['i1', 'i2'], ran_uids: ['i1', 'i2'], current_uid: null, complete: true }));
    });
    expect(screen.getByText(/worked through every snippet/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /submit prediction/i })).not.toBeInTheDocument();
  });
});
