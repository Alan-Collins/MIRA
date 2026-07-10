import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { RUN_HIDDEN_TESTS_NOTICE } from './scripts';

// The view reads `advance` and the current `stepId` from the TourController context. Mock the module
// so we can spy on advance and drive the playback gate without mounting the whole controller.
const mockAdvance = vi.fn();
let mockStepId = 'exercise-playback';
vi.mock('./TourController', () => ({
  useTour: () => ({ advance: mockAdvance, exitTour: vi.fn(), stepId: mockStepId }),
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
  mockStepId = 'exercise-playback';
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
  for (let i = 0; i < 120; i++) tick(500);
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

  it('exposes the three interface-highlight anchors for the intro steps', () => {
    render(<TourPairCodingView />);
    expect(document.querySelector('[data-tour-id="pair-code"]')).not.toBeNull();
    expect(document.querySelector('[data-tour-id="pair-terminal"]')).not.toBeNull();
    expect(document.querySelector('[data-tour-id="pair-chat"]')).not.toBeNull();
  });

  it('holds the conversation until the playback step is active', () => {
    // On an intro step the view is mounted but the script is gated off.
    mockStepId = 'exercise-brief';
    render(<TourPairCodingView />);

    // No playback controls, and time passing changes nothing.
    expect(screen.queryByRole('button', { name: 'Pause' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
    const before = document.body.textContent;
    tick(20000);
    expect(document.body.textContent).toBe(before);
    expect(mockAdvance).not.toHaveBeenCalled();
  });

  it('opens with the AI restating the task, then a human approach, before any code is written', () => {
    render(<TourPairCodingView />);

    // Beat 1/2/3: the partner restates the task and the student proposes zip — all before the
    // editor changes from the starter stub (the basic loop isn't typed until ~9.5s in).
    for (let i = 0; i < 16; i++) tick(500);
    expect(screen.getByText(/count the mismatches between two/i)).toBeInTheDocument();
    expect(screen.getByText(/loop over both sequences together with zip/i)).toBeInTheDocument();
    expect(screen.getByText(/Go ahead and write it/i)).toBeInTheDocument();
    // The editor still holds the untouched starter stub at this point.
    expect(editorText()).toContain('# TODO: implement');
    expect(editorText()).not.toContain('count += 1');
  });

  it('populates the editor, runs it, then completes with the N-skip guard', () => {
    render(<TourPairCodingView />);
    playToEnd();

    // The basic loop and then the finished guarded version were both typed.
    expect(editorText()).toContain('count += 1');
    expect(editorText()).toContain('continue');
    // Both runs printed; the second reflects the ignored N position.
    expect(screen.getByText(/Mismatches: 2/)).toBeInTheDocument();
    expect(screen.getByText(/Mismatches: 1/)).toBeInTheDocument();
    // The partner confirms the exercise is finished (no "in progress" ending).
    expect(screen.getByText(/you've finished the exercise/i)).toBeInTheDocument();
  });

  it('shows the run_hidden_tests system pill with the exact TOOL_NOTICES copy', () => {
    render(<TourPairCodingView />);
    playToEnd();
    // Byte-for-byte fidelity with the shipped backend notice (rendered on each hidden-test run).
    const pills = screen.getAllByText(RUN_HIDDEN_TESTS_NOTICE);
    expect(pills.length).toBeGreaterThan(0);
    expect(pills[0]).toHaveClass('msg-system');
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
    const bodyAtPause = document.body.textContent;

    // Time passes while paused: the transcript does not grow.
    tick(20000);
    expect(document.body.textContent).toBe(bodyAtPause);
    expect(mockAdvance).not.toHaveBeenCalled();

    // Skip synchronously flushes everything and completes the playback exactly once.
    act(() => {
      screen.getByRole('button', { name: 'Skip to end' }).click();
    });
    expect(screen.getAllByText(RUN_HIDDEN_TESTS_NOTICE).length).toBeGreaterThan(0);
    expect(screen.getByText(/What do you think should happen/i)).toBeInTheDocument();
    expect(screen.getByText(/you've finished the exercise/i)).toBeInTheDocument();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
    // The bar disappears once done.
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
  });
});
