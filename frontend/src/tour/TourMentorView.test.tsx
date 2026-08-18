import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import {
  LIST_STUDENT_EXERCISES_NOTICE,
  CREATE_EXERCISE_NOTICE,
  MENTOR_PRACTICE_EXERCISE_ID,
} from './scripts';
import { TOUR_CONVERSATIONS } from './demoData';

// The view reads `advance` from the TourController context. Mock the module so we can spy on it
// without mounting the whole controller (modal, spotlight, sessionStorage step machine).
const mockAdvance = vi.fn();
let mockStepId = 'mentor-playback';
vi.mock('./TourController', () => ({
  useTour: () => ({
    advance: mockAdvance,
    exitTour: vi.fn(),
    stepId: mockStepId,
    back: vi.fn(),
    canGoBack: true,
    runId: 0,
  }),
}));

// navigate() is a fire-and-forget event dispatch — capture it instead of wiring the real router.
vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));

import { TourMentorView } from './TourMentorView';
import { navigate } from '../lib/navigate';

// The playback engine drives the whole view on chained setTimeouts; fake timers let us step it
// deterministically (mirrors the TourPairCodingView test patterns). The tour keeps the chat input
// visible but inert via tour.css (`.tour-chat .chat-input-row{pointer-events:none}`); jsdom doesn't
// load that stylesheet, so inject the rule so computed styles reflect the real mechanism.
let tourStyle: HTMLStyleElement;
beforeEach(() => {
  vi.useFakeTimers();
  mockAdvance.mockClear();
  mockStepId = 'mentor-playback';
  vi.mocked(navigate).mockClear();
  tourStyle = document.createElement('style');
  tourStyle.textContent = '.tour-chat .chat-input-row { pointer-events: none; }';
  document.head.appendChild(tourStyle);
});
afterEach(() => {
  vi.useRealTimers();
  tourStyle.remove();
});

/** Advance the playback clock inside act() so React flushes the resulting state updates. */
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

describe('TourMentorView', () => {
  it('renders the canned conversation sidebar titles', () => {
    render(<TourMentorView />);
    for (const conv of TOUR_CONVERSATIONS) {
      expect(screen.getByText(conv.title as string)).toBeInTheDocument();
    }
  });

  it('renders a visible but inert chat input, mirroring a real exercise', () => {
    render(<TourMentorView />);
    const panel = document.querySelector('.chat-panel');
    expect(panel).not.toBeNull();
    expect(panel).toHaveClass('tour-chat');
    const input = screen.getByPlaceholderText(/Type a message/i);
    expect(input).toBeVisible();
    expect(input.closest('.chat-input-row')).not.toBeNull();
  });

  it('streams the conversation, showing both tool-notice pills with the exact TOOL_NOTICES copy', () => {
    render(<TourMentorView />);
    skipToEnd();

    // The greeting and the student's conceptual question landed.
    expect(screen.getByText(/What would you like to go over/i)).toBeInTheDocument();
    expect(screen.getByText(/why N is not a different base/i)).toBeInTheDocument();
    // No time-limit framing: MIRA has no timers, so the student never "ran out of time".
    expect(document.body.textContent?.toLowerCase()).not.toContain('ran out of time');

    // Both tool-use pills render byte-for-byte with the shipped backend notices.
    const listPill = screen.getByText(LIST_STUDENT_EXERCISES_NOTICE);
    const createPill = screen.getByText(CREATE_EXERCISE_NOTICE);
    expect(listPill).toHaveClass('msg-system');
    expect(createPill).toHaveClass('msg-system');
    expect(LIST_STUDENT_EXERCISES_NOTICE).toBe(
      'using list_student_exercises to look up your exercise history',
    );
    expect(CREATE_EXERCISE_NOTICE).toBe(
      'using create_exercise to build a custom practice exercise for you',
    );

    // The mentor explains the concept (N is unknown, not different); the student consolidates it.
    expect(screen.getByText(/N isn't a fifth base/i)).toBeInTheDocument();
    expect(screen.getByText(/isn't the same as/i)).toBeInTheDocument();
  });

  it('renders the create_exercise practice link but leaves it inert (no navigation on click)', () => {
    render(<TourMentorView />);
    skipToEnd();

    const link = screen.getByRole('link', { name: /Practice: ignoring unknown bases/i });
    expect(link).toHaveAttribute('href', `#/exercise/${MENTOR_PRACTICE_EXERCISE_ID}`);

    const hashBefore = window.location.hash;
    act(() => {
      link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
    });
    // The tour intercepts the link: no hash navigation, and the tour never advances off a click.
    expect(window.location.hash).toBe(hashBefore);
    expect(navigate).not.toHaveBeenCalled();
  });

  it('calls advance() exactly once when the script completes', () => {
    render(<TourMentorView />);
    expect(mockAdvance).not.toHaveBeenCalled();
    skipToEnd();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
  });

  it('auto-plays on open, streaming past the greeting without any play click', () => {
    render(<TourMentorView />);

    // The greeting (beat 0) shows on mount, but the student's follow-up question has not streamed…
    expect(screen.getByText(/What would you like to go over/i)).toBeInTheDocument();
    expect(screen.queryByText(/why N is not a different base/i)).toBeNull();
    // …until the clock runs on its own — nobody pressed Play.
    tick(20000);
    expect(screen.getByText(/why N is not a different base/i)).toBeInTheDocument();
  });

  it('auto-plays on open; pause halts playback; skip flushes the full transcript, advancing once', () => {
    render(<TourMentorView />);

    // Playback starts on its own — let it stream past the greeting, then pause.
    tick(800);
    clickButton('Pause');
    const bodyAtPause = document.body.textContent ?? '';

    // Time passes while paused: the transcript does not grow.
    tick(20000);
    expect(document.body.textContent).toBe(bodyAtPause);
    expect(mockAdvance).not.toHaveBeenCalled();

    // Skip synchronously flushes everything and completes the playback exactly once.
    skipToEnd();
    expect(screen.getByText(LIST_STUDENT_EXERCISES_NOTICE)).toBeInTheDocument();
    expect(screen.getByText(CREATE_EXERCISE_NOTICE)).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /Practice: ignoring unknown bases/i }),
    ).toBeInTheDocument();
    expect(mockAdvance).toHaveBeenCalledTimes(1);
    // The playback bar disappears once done.
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
  });
});

describe('TourMentorView — phone layout', () => {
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

  it('renders a History|Chat toggle and shows the chat (playback) panel by default', () => {
    const { container } = render(<TourMentorView />);
    expect(screen.getByRole('button', { name: 'History' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
    const body = container.querySelector('.mentor-standalone-body')!;
    expect(body.classList.contains('phone-show-chat')).toBe(true);
    expect(body.classList.contains('phone-show-history')).toBe(false);
  });

  it('switches to the conversation history when the History toggle is tapped', () => {
    const { container } = render(<TourMentorView />);
    clickButton('History');
    const body = container.querySelector('.mentor-standalone-body')!;
    expect(body.classList.contains('phone-show-history')).toBe(true);
    expect(body.classList.contains('phone-show-chat')).toBe(false);
  });
});

describe('TourMentorView — a scene the tour has already played', () => {
  // Reachable by stepping back from the finale onto "leave the mentor": the
  // conversation is shown finished rather than replayed from the top, and its
  // completion must not hand the tour forward to the finale again.
  it('mounts complete on the step after the playback, without advancing the tour', () => {
    mockStepId = 'leave-mentor';
    render(<TourMentorView />);
    expect(document.body.textContent).toContain(CREATE_EXERCISE_NOTICE);
    expect(mockAdvance).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Skip to end' })).toBeNull();
  });
});
