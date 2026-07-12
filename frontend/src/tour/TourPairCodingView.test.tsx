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
// deterministically. The tour keeps the chat input visible but inert via tour.css
// (`.tour-chat .chat-input-row{pointer-events:none}`); jsdom doesn't load that stylesheet, so
// inject the rule so computed styles reflect the real mechanism.
let tourStyle: HTMLStyleElement;
beforeEach(() => {
  vi.useFakeTimers();
  mockAdvance.mockClear();
  mockStepId = 'exercise-playback';
  tourStyle = document.createElement('style');
  tourStyle.textContent = '.tour-chat .chat-input-row { pointer-events: none; }';
  document.head.appendChild(tourStyle);
});
afterEach(() => {
  vi.useRealTimers();
  tourStyle.remove();
});

function tick(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

function clickButton(name: string) {
  act(() => {
    screen.getByRole('button', { name }).click();
  });
}

/** Skip synchronously to the end — the deterministic way to assert the full transcript. */
function skipToEnd() {
  clickButton('Skip to end');
}

/** Advance the playback one beat via the forward (▶) control. */
function stepForward() {
  clickButton('Step forward');
}

function editorText() {
  return screen.getByRole('textbox', { name: /code/i }).textContent ?? '';
}

describe('TourPairCodingView', () => {
  it('renders the read-only editor seeded with the starter stub and a visible but inert chat input', () => {
    render(<TourPairCodingView />);
    const editor = screen.getByRole('textbox', { name: /code/i });
    expect(editor.textContent).toContain('count_mismatches');
    expect(screen.getByText(/editing disabled/i)).toBeInTheDocument();
    // The chat input mirrors a real exercise: shown, but its row is made inert by tour.css.
    const panel = document.querySelector('.chat-panel');
    expect(panel).not.toBeNull();
    expect(panel).toHaveClass('tour-chat');
    const input = screen.getByPlaceholderText(/Type a message/i);
    expect(input).toBeVisible();
    expect(input.closest('.chat-input-row')).not.toBeNull();
  });

  it('exposes the three interface-highlight anchors for the intro steps', () => {
    render(<TourPairCodingView />);
    expect(document.querySelector('[data-tour-id="pair-code"]')).not.toBeNull();
    expect(document.querySelector('[data-tour-id="pair-terminal"]')).not.toBeNull();
    expect(document.querySelector('[data-tour-id="pair-chat"]')).not.toBeNull();
  });

  it('holds the conversation until the playback step is active', () => {
    mockStepId = 'exercise-brief';
    render(<TourPairCodingView />);

    expect(screen.queryByRole('button', { name: 'Auto-play' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
    const before = document.body.textContent;
    tick(20000);
    expect(document.body.textContent).toBe(before);
    expect(mockAdvance).not.toHaveBeenCalled();
  });

  it('opens paused after the AI restates the task, then steps through the human approach before any code', () => {
    render(<TourPairCodingView />);

    // Beat 0 (the partner restating the task) is shown on mount; playback is paused.
    expect(screen.getByText(/count the mismatches between two/i)).toBeInTheDocument();
    expect(screen.queryByText(/loop over both sequences together with zip/i)).toBeNull();

    // Step forward through the student's approach and the partner's go-ahead — still no code typed.
    stepForward();
    expect(screen.getByText(/loop over both sequences together with zip/i)).toBeInTheDocument();
    stepForward();
    expect(screen.getByText(/Go ahead and write it/i)).toBeInTheDocument();
    expect(editorText()).toContain('# TODO: implement');
    expect(editorText()).not.toContain('count += 1');
  });

  it('populates the editor, runs it, then completes with the N-skip guard', () => {
    render(<TourPairCodingView />);
    skipToEnd();

    expect(editorText()).toContain('count += 1');
    expect(editorText()).toContain('continue');
    expect(screen.getByText(/Mismatches: 2/)).toBeInTheDocument();
    expect(screen.getByText(/Mismatches: 1/)).toBeInTheDocument();
    expect(screen.getByText(/you've finished the exercise/i)).toBeInTheDocument();
  });

  it('shows the run_hidden_tests system pill with the exact TOOL_NOTICES copy', () => {
    render(<TourPairCodingView />);
    skipToEnd();
    const pills = screen.getAllByText(RUN_HIDDEN_TESTS_NOTICE);
    expect(pills.length).toBeGreaterThan(0);
    expect(pills[0]).toHaveClass('msg-system');
    expect(RUN_HIDDEN_TESTS_NOTICE).toBe(
      "using run_hidden_tests to privately check your current code against the exercise's hidden tests",
    );
  });

  it('makes the AI turn a behavioural question with no test-failure leakage', () => {
    render(<TourPairCodingView />);
    skipToEnd();
    const aiLine = screen.getByText(/an 'N' in a DNA sequence means/i);
    expect(aiLine.textContent).toContain('?');
    expect(aiLine.textContent?.toLowerCase()).not.toContain('tests failed');
    expect(aiLine.textContent?.toLowerCase()).not.toContain('assert');
    expect(document.body.textContent?.toLowerCase()).not.toContain('tests failed');
  });

  it('calls advance() exactly once when the script completes', () => {
    render(<TourPairCodingView />);
    expect(mockAdvance).not.toHaveBeenCalled();
    skipToEnd();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
  });

  it('auto-play then pause halts playback; skip flushes the full transcript, advancing once', () => {
    render(<TourPairCodingView />);

    // Start streaming, then pause partway.
    clickButton('Auto-play');
    tick(1000);
    clickButton('Pause');
    const bodyAtPause = document.body.textContent;

    tick(20000);
    expect(document.body.textContent).toBe(bodyAtPause);
    expect(mockAdvance).not.toHaveBeenCalled();

    skipToEnd();
    expect(screen.getAllByText(RUN_HIDDEN_TESTS_NOTICE).length).toBeGreaterThan(0);
    expect(screen.getByText(/an 'N' in a DNA sequence means/i)).toBeInTheDocument();
    expect(screen.getByText(/you've finished the exercise/i)).toBeInTheDocument();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
  });

  it('steps backward to rebuild an earlier state', () => {
    render(<TourPairCodingView />);
    // Advance two beats, then step back one.
    stepForward();
    expect(screen.getByText(/loop over both sequences together with zip/i)).toBeInTheDocument();
    clickButton('Step back');
    // The student's approach is rebuilt away; only the greeting remains.
    expect(screen.queryByText(/loop over both sequences together with zip/i)).toBeNull();
    expect(screen.getByText(/count the mismatches between two/i)).toBeInTheDocument();
    // Back at the first turn, the step-back control is disabled.
    expect(screen.getByRole('button', { name: 'Step back' })).toBeDisabled();
  });
});
