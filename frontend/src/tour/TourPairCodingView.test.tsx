import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { RUN_HIDDEN_TESTS_NOTICE } from './scripts';

// The view reads `advance` and the current `stepId` from the TourController context. Mock the module
// so we can spy on advance and drive the playback gate without mounting the whole controller.
const mockAdvance = vi.fn();
let mockStepId = 'exercise-playback';
let mockRunId = 0;
vi.mock('./TourController', () => ({
  useTour: () => ({
    advance: mockAdvance,
    exitTour: vi.fn(),
    stepId: mockStepId,
    back: vi.fn(),
    canGoBack: true,
    runId: mockRunId,
  }),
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
  mockRunId = 0;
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

  it('shows no Source/Diff toggle while the code is still the untouched starter', () => {
    mockStepId = 'pair-ui-code'; // interface intro — playback has not started, code == starter
    render(<TourPairCodingView />);
    expect(screen.queryByRole('button', { name: 'Diff' })).toBeNull();
  });

  it('offers a Source/Diff toggle once code is written, defaulting to the source editor', () => {
    render(<TourPairCodingView />);
    skipToEnd(); // writes the student's solution, so a diff against the starter exists

    // The editor (source) is the default view; the toggle is now available.
    expect(screen.getByRole('button', { name: 'Source' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Diff' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: /code/i })).toBeInTheDocument();

    // Diff replaces the editor with a starter→final line diff (added lines present).
    clickButton('Diff');
    expect(screen.queryByRole('textbox', { name: /code/i })).toBeNull();
    expect(document.querySelector('.diff-add')).not.toBeNull();

    // …and back to the source editor.
    clickButton('Source');
    expect(screen.getByRole('textbox', { name: /code/i })).toBeInTheDocument();
  });

  it('diffs each edit against the previous code state, not the original starter', () => {
    render(<TourPairCodingView />);
    skipToEnd(); // two scripted edits: the basic loop, then the N-guard fix
    clickButton('Diff');

    // The guard added in the *final* edit shows as an addition…
    const addRows = Array.from(document.querySelectorAll('tr.diff-add')).map((r) => r.textContent ?? '');
    expect(addRows.some((t) => t.includes('== "N"'))).toBe(true);

    // …but the loop body already present in the prior (basic-loop) version is
    // unchanged *context*, not an addition. If the baseline were still pinned to
    // the empty starter, `count = 0` would show as an added line — this proves the
    // comparator advanced to the previous code state after the first edit.
    const bodyRow = Array.from(document.querySelectorAll('tr')).find((r) =>
      (r.textContent ?? '').includes('count = 0'),
    );
    expect(bodyRow).toBeDefined();
    expect(bodyRow).not.toHaveClass('diff-add');
  });

  it('holds the conversation until the playback step is active', () => {
    mockStepId = 'exercise-brief';
    render(<TourPairCodingView />);

    expect(screen.queryByRole('button', { name: 'Play' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
    const before = document.body.textContent;
    tick(20000);
    expect(document.body.textContent).toBe(before);
    expect(mockAdvance).not.toHaveBeenCalled();
  });

  it('opens on the AI restating the task, then steps through the human approach before any code', () => {
    render(<TourPairCodingView />);

    // Beat 0 (the partner restating the task) is shown on mount; nothing past it has streamed yet.
    expect(screen.getByText(/count the mismatches between two/i)).toBeInTheDocument();
    expect(screen.queryByText(/loop over both sequences together with zip/i)).toBeNull();

    // Step forward (which pauses the auto-play) through the student's approach and the partner's
    // go-ahead — still no code typed.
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

  it('begins streaming automatically on open, with no play click', () => {
    render(<TourPairCodingView />);

    // Only beat 0 is on screen at first…
    expect(screen.queryByText(/loop over both sequences together with zip/i)).toBeNull();
    // …but the conversation advances on its own as the clock runs — nobody pressed Play.
    tick(20000);
    expect(screen.getByText(/loop over both sequences together with zip/i)).toBeInTheDocument();
  });

  it('auto-plays on open; pause halts playback; skip flushes the full transcript, advancing once', () => {
    render(<TourPairCodingView />);

    // Playback starts on its own — let it stream a little, then pause partway.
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

describe('TourPairCodingView — phone layout', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    window.matchMedia = vi.fn().mockReturnValue({
      matches: true, // phone
      media: '(max-width: 700px)',
      addEventListener: () => {},
      removeEventListener: () => {},
    }) as unknown as typeof window.matchMedia;
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  const wrapperFor = (id: string) => document.querySelector(`[data-tour-id="${id}"]`)!;
  const isHidden = (id: string) => wrapperFor(id).classList.contains('tour-hidden');

  it('renders a Chat|Code|Terminal toggle only on phones', () => {
    render(<TourPairCodingView />);
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Code' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Terminal' })).toBeInTheDocument();
  });

  it('auto-selects the code panel while the code-intro step is highlighted', () => {
    mockStepId = 'pair-ui-code';
    render(<TourPairCodingView />);
    expect(isHidden('pair-code')).toBe(false);
    expect(isHidden('pair-terminal')).toBe(true);
    expect(isHidden('pair-chat')).toBe(true);
  });

  it('auto-selects the terminal panel while the terminal-intro step is highlighted', () => {
    mockStepId = 'pair-ui-terminal';
    render(<TourPairCodingView />);
    expect(isHidden('pair-terminal')).toBe(false);
    expect(isHidden('pair-code')).toBe(true);
    expect(isHidden('pair-chat')).toBe(true);
  });

  it('shows the chat panel during playback and lets the visitor switch panels via the toggle', () => {
    mockStepId = 'exercise-playback';
    render(<TourPairCodingView />);
    expect(isHidden('pair-chat')).toBe(false);

    clickButton('Code');
    expect(isHidden('pair-code')).toBe(false);
    expect(isHidden('pair-chat')).toBe(true);
  });

  it('follows the action: stepping onto a code-editing beat reveals the code panel', () => {
    mockStepId = 'exercise-playback';
    render(<TourPairCodingView />);
    // Playback opens on the chat; nothing is on the code panel yet.
    expect(isHidden('pair-chat')).toBe(false);

    // Step forward until the first code edit lands; the view should follow to code.
    for (let i = 0; i < 8 && !editorText().includes('count += 1'); i++) stepForward();
    expect(editorText()).toContain('count += 1');
    expect(isHidden('pair-code')).toBe(false);
    expect(isHidden('pair-chat')).toBe(true);
    expect(isHidden('pair-terminal')).toBe(true);
  });
});

describe('TourPairCodingView — the tour stepping back', () => {
  // Back bumps the run id. The view must rebuild every panel from the top, because
  // a finished script cannot advance the tour a second time — a visitor stepping
  // back onto the playback step would otherwise face a dead, complete transcript.
  it('replays the script from the first beat when the run id changes', () => {
    const { rerender } = render(<TourPairCodingView />);
    skipToEnd();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
    expect(editorText()).toContain('== "N"'); // the final scripted edit landed

    mockRunId = 1;
    act(() => { rerender(<TourPairCodingView />); });

    // Editor and terminal are back to their pristine state…
    expect(editorText()).not.toContain('== "N"');
    expect(document.querySelector('.terminal-line')).toBeNull();
    // …and the transcript can run to the end again, handing the tour on afresh.
    skipToEnd();
    expect(mockAdvance).toHaveBeenCalledTimes(2);
  });
});

describe('TourPairCodingView — a scene the tour has already played', () => {
  // Stepping back from the assessment modal onto "leave the exercise" remounts this
  // view. It must come back as the visitor left it — solution written, tests run,
  // conversation complete — and must not re-fire the hand-off that already ran.
  it('mounts complete on the step after the playback, without advancing the tour', () => {
    mockStepId = 'leave-exercise';
    render(<TourPairCodingView />);
    expect(editorText()).toContain('== "N"');
    expect(document.body.textContent).toContain(RUN_HIDDEN_TESTS_NOTICE);
    expect(mockAdvance).not.toHaveBeenCalled();
    // Nothing left to play, so the transport is gone.
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
  });

  it('still mounts pristine on the steps before the playback', () => {
    mockStepId = 'pair-ui-code';
    render(<TourPairCodingView />);
    expect(editorText()).not.toContain('== "N"');
    expect(document.body.textContent).not.toContain(RUN_HIDDEN_TESTS_NOTICE);
  });
});
