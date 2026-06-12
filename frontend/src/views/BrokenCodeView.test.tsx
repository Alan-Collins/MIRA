import { describe, it, expect, vi, beforeAll, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ServerMessage } from '../lib/protocol';
import { makeHistorySnapshot, makeHistoryMessage } from '../test/fixtures';
import { BrokenCodeView } from './BrokenCodeView';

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
  getOrCreateConvId: () => 'broken-code-test-id',
  freshConvId: () => 'broken-code-test-id-fresh',
  getOrCreateMentorConvIdForParent: () => 'mentor-test-id',
}));

vi.mock('../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'testuser',
  getUserRole: () => 'user',
}));

const mockFetch = vi.fn();

// CodeMirror requires ResizeObserver which jsdom doesn't provide.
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

const MOCK_EXERCISE = {
  id: 7,
  kind: 'broken_code',
  title: 'Off By One',
  description: 'sum_to(n) should return the sum of 1..n.',
  starter_code: 'def sum_to(n):\n    return sum(range(n))\n',
  starter_code_language: 'python',
  allow_student_reset: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function renderView() {
  return render(
    <BrokenCodeView
      routeState={{ exerciseId: 7, convId: 'broken-code-test-id', exercise: MOCK_EXERCISE }}
    />
  );
}

async function fillAndSubmitDiagnosis() {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/intended to do/i), 'Sum 1..n inclusive');
  await user.type(screen.getByLabelText(/wrong with it/i), 'range(n) stops at n-1');
  await user.type(screen.getByLabelText(/fix it/i), 'use range(1, n + 1)');
  await user.click(screen.getByRole('button', { name: /submit diagnosis/i }));
}

describe('BrokenCodeView — diagnosis gate', () => {
  it('shows the diagnosis form and locks the editor before submission', () => {
    renderView();
    act(() => {
      capturedOnMessage(makeHistorySnapshot('broken-code-test-id', []));
    });

    expect(screen.getByText(/diagnose before you edit/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/intended to do/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^run$/i })).not.toBeInTheDocument();
    const editor = screen.getByLabelText('code editor');
    expect(editor.getAttribute('contenteditable')).not.toBe('true');
  });

  it('requires all three answers before enabling submit', async () => {
    renderView();
    const user = userEvent.setup();
    const submit = screen.getByRole('button', { name: /submit diagnosis/i });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText(/intended to do/i), 'Sums numbers');
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText(/wrong with it/i), 'off by one');
    await user.type(screen.getByLabelText(/fix it/i), 'fix the range');
    expect(submit).toBeEnabled();
  });

  it('submitting sends a [DIAGNOSIS] chat message and unlocks the editor', async () => {
    renderView();
    await fillAndSubmitDiagnosis();

    const chatSends = mockSend.mock.calls
      .map(([msg]) => msg)
      .filter((m) => m.type === 'chat_message');
    expect(chatSends).toHaveLength(1);
    expect(chatSends[0].content).toMatch(/^\[DIAGNOSIS\]/);
    expect(chatSends[0].content).toContain('Sum 1..n inclusive');
    expect(chatSends[0].content).toContain('range(n) stops at n-1');
    expect(chatSends[0].content).toContain('use range(1, n + 1)');

    expect(screen.queryByText(/diagnose before you edit/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^run$/i })).toBeInTheDocument();
  });

  it('treats an existing [DIAGNOSIS] message in history as already submitted', () => {
    renderView();
    act(() => {
      capturedOnMessage(
        makeHistorySnapshot('broken-code-test-id', [
          makeHistoryMessage({ role: 'user', content: '[DIAGNOSIS]\nIntended behavior: sums\nThe bug: off by one\nProposed fix: fix range' }),
          makeHistoryMessage({ role: 'assistant', content: 'Good start — what does range(n) produce?' }),
        ])
      );
    });

    expect(screen.queryByText(/diagnose before you edit/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^run$/i })).toBeInTheDocument();
  });

  it('seeds the editor with the buggy starter code from code_update', () => {
    renderView();
    act(() => {
      capturedOnMessage({
        type: 'code_update',
        filename: 'solution.py',
        language: 'python',
        content: MOCK_EXERCISE.starter_code,
      });
    });
    expect(screen.getByText(/sum\(range\(n\)\)/)).toBeInTheDocument();
  });

  it('labels coach replies with the Debugging Coach sender', () => {
    renderView();
    act(() => {
      capturedOnMessage({
        type: 'chat_message',
        conv_id: 'broken-code-test-id',
        sender: 'Debugging Coach',
        content: 'Read the code first.',
        timestamp: '2026-01-01T00:00:01Z',
      });
    });
    expect(screen.getByText('Debugging Coach')).toBeInTheDocument();
    expect(screen.getByText('Read the code first.')).toBeInTheDocument();
  });
});

describe('BrokenCodeView — streamed replies (chat_chunk / chat_done)', () => {
  it('accumulates chat_chunk deltas into a single growing bubble', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Let me ' });
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'think.' });
    });
    expect(screen.getByText('Let me think.')).toBeInTheDocument();
    expect(screen.getAllByText('Debugging Coach')).toHaveLength(1);
  });

  it('suppresses the typing indicator once the first chunk arrives', () => {
    renderView();
    act(() => {
      capturedOnMessage(
        makeHistorySnapshot('broken-code-test-id', [
          makeHistoryMessage({ role: 'user', content: '[DIAGNOSIS] something' }),
        ])
      );
    });
    expect(screen.getByLabelText('Waiting for reply')).toBeInTheDocument();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Looking' });
    });
    expect(screen.queryByLabelText('Waiting for reply')).not.toBeInTheDocument();
  });

  it('chat_done finalizes the bubble so a later chunk starts a new one', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'First reply' });
      capturedOnMessage({ type: 'chat_done', conv_id: 'broken-code-test-id', ts: '2026-06-12T00:00:01Z' });
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Second reply' });
    });
    expect(screen.getByText('First reply')).toBeInTheDocument();
    expect(screen.getByText('Second reply')).toBeInTheDocument();
    expect(screen.getAllByText('Debugging Coach')).toHaveLength(2);
  });

  it('a reset chunk discards the pending bubble (tool-use preamble)', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Running the hidden tests' });
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: '', reset: true });
    });
    expect(screen.queryByText('Running the hidden tests')).not.toBeInTheDocument();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-test-id', sender: 'Debugging Coach', delta: 'Tests pass now.' });
      capturedOnMessage({ type: 'chat_done', conv_id: 'broken-code-test-id', ts: '2026-06-12T00:00:02Z' });
    });
    expect(screen.getByText('Tests pass now.')).toBeInTheDocument();
    expect(screen.getAllByText('Debugging Coach')).toHaveLength(1);
  });

  it('ignores chunks addressed to a different conversation', () => {
    renderView();
    act(() => {
      capturedOnMessage({ type: 'chat_chunk', conv_id: 'broken-code-other', sender: 'Debugging Coach', delta: 'not for us' });
    });
    expect(screen.queryByText('not for us')).not.toBeInTheDocument();
  });
});
