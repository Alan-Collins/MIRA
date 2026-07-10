import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { RUN_HIDDEN_TESTS_NOTICE } from './scripts';

// The view reads `advance` from the TourController context. Mock the module so we can spy on it
// without mounting the whole controller (modal, spotlight, sessionStorage step machine).
const mockAdvance = vi.fn();
vi.mock('./TourController', () => ({
  useTour: () => ({ advance: mockAdvance, exitTour: vi.fn() }),
}));

// navigate() is a fire-and-forget event dispatch — capture it instead of wiring the real router.
vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));

import { TourPairCodingView } from './TourPairCodingView';

// The playback engine drives the whole view on chained setTimeouts; fake timers let us step it
// deterministically (mirrors the useTourScript + PairCodingView test patterns).
// The tour hides the chat input purely via tour.css (`.tour-chat .chat-input-row{display:none}`).
// jsdom doesn't load that stylesheet, so inject the rule under test to make `toBeVisible()` reflect
// the real mechanism.
let tourStyle: HTMLStyleElement;
beforeEach(() => {
  vi.useFakeTimers();
  mockAdvance.mockClear();
  tourStyle = document.createElement('style');
  tourStyle.textContent = '.tour-chat .chat-input-row { display: none; }';
  document.head.appendChild(tourStyle);
});
afterEach(() => {
  vi.useRealTimers();
  tourStyle.remove();
});

/** Advance the playback clock inside act() so React flushes the resulting state updates. Bounded
 *  steps (never runAllTimers) so a stray CodeMirror re-measure loop can't hang the test. */
function tick(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

/** Drain the whole script in bounded chunks. */
function playToEnd() {
  for (let i = 0; i < 60; i++) tick(500);
}

function editorText() {
  return screen.getByRole('textbox', { name: /code/i }).textContent ?? '';
}

describe('TourPairCodingView', () => {
  it('renders the read-only editor seeded with the starter stub and no chat input', () => {
    render(<TourPairCodingView />);
    const editor = screen.getByRole('textbox', { name: /code/i });
    // The starter stub is present before playback mutates the buffer.
    expect(editor.textContent).toContain('count_mismatches');
    // The panel is read-only (EditableCodePanel renders its editing-disabled notice).
    expect(screen.getByText(/editing disabled/i)).toBeInTheDocument();
    // The chat input is hidden in the tour: its row lives under the `tour-chat` container that
    // tour.css collapses. The textarea must not be an available control.
    const panel = document.querySelector('.chat-panel');
    expect(panel).not.toBeNull();
    expect(panel).toHaveClass('tour-chat');
    expect(screen.queryByPlaceholderText(/Type a message/i)).not.toBeVisible();
  });

  it('populates the editor, then the terminal, then the chat transcript in script order', () => {
    render(<TourPairCodingView />);

    // Beat 1: the basic loop is typed into the editor before anything reaches the chat.
    tick(4000);
    expect(editorText()).toContain('count += 1');
    expect(screen.queryByText(/Mismatches: 2/)).toBeNull();

    // Beat 1 message + beat 2 terminal run land, still no AI reply.
    playToEnd();
    expect(screen.getByText(/looped over both sequences/i)).toBeInTheDocument();
    expect(screen.getByText(/Mismatches: 2/)).toBeInTheDocument();
  });

  it('shows the run_hidden_tests system pill with the exact TOOL_NOTICES copy', () => {
    render(<TourPairCodingView />);
    playToEnd();
    // Byte-for-byte fidelity with the shipped backend notice.
    const pill = screen.getByText(RUN_HIDDEN_TESTS_NOTICE);
    expect(pill).toHaveClass('msg-system');
    expect(RUN_HIDDEN_TESTS_NOTICE).toBe(
      "using run_hidden_tests to privately check your current code against the exercise's hidden tests",
    );
  });

  it('makes the AI turn a behavioural question with no test-failure leakage', () => {
    render(<TourPairCodingView />);
    playToEnd();
    const aiLine = screen.getByText(/What do you think should happen/i);
    expect(aiLine.textContent).toContain('?');
    // The driver never reveals hidden-test failures or output.
    expect(aiLine.textContent?.toLowerCase()).not.toContain('tests failed');
    expect(aiLine.textContent?.toLowerCase()).not.toContain('assert');
    expect(document.body.textContent?.toLowerCase()).not.toContain('tests failed');
  });

  it('calls advance() exactly once when the script completes', () => {
    render(<TourPairCodingView />);
    expect(mockAdvance).not.toHaveBeenCalled();
    playToEnd();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
  });

  it('pause halts playback and skip flushes the full transcript, advancing once', () => {
    render(<TourPairCodingView />);

    // Let the first beat begin, then pause.
    tick(1000);
    act(() => {
      screen.getByRole('button', { name: 'Pause' }).click();
    });
    const editorAtPause = editorText();

    // Time passes while paused: the transcript does not grow.
    tick(20000);
    expect(editorText()).toBe(editorAtPause);
    expect(mockAdvance).not.toHaveBeenCalled();

    // Skip synchronously flushes everything and completes the playback exactly once.
    act(() => {
      screen.getByRole('button', { name: 'Skip to end' }).click();
    });
    expect(screen.getByText(RUN_HIDDEN_TESTS_NOTICE)).toBeInTheDocument();
    expect(screen.getByText(/What do you think should happen/i)).toBeInTheDocument();
    expect(screen.getByText(/I guess if a base is N/i)).toBeInTheDocument();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
    // The bar disappears once done.
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
  });
});
