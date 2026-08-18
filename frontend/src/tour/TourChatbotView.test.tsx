import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { WHY_MIRA_USER_PROMPT } from './whyMiraScript';

// The view reads `stepId`/`advance` from the TourController context. Mock the module so we can
// spy on advance and vary the active step without mounting the whole controller.
const mockAdvance = vi.fn();
let mockStepId = 'why-chatbot';
vi.mock('./TourController', () => ({
  useTour: () => ({
    stepId: mockStepId,
    advance: mockAdvance,
    exitTour: vi.fn(),
    back: vi.fn(),
    canGoBack: true,
    runId: 0,
  }),
}));

import { TourChatbotView } from './TourChatbotView';

beforeEach(() => {
  vi.useFakeTimers();
  mockAdvance.mockClear();
  mockStepId = 'why-chatbot';
});
afterEach(() => vi.useRealTimers());

/** Advance the playback clock inside act() so React flushes the resulting state updates. */
function tick(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

/** The thinking pause, then the chained zero-delay dump tick. */
function playToAnswer() {
  tick(1500);
  tick(1);
}

describe('TourChatbotView', () => {
  it('opens with the student prompt and a typing indicator, but no answer yet', () => {
    render(<TourChatbotView />);
    expect(screen.getByText(WHY_MIRA_USER_PROMPT)).toBeInTheDocument();
    expect(screen.getByLabelText('Waiting for reply')).toBeInTheDocument();
    expect(document.body.textContent).not.toContain('count_mismatches');
  });

  it('lands the complete answer at once after the thinking beat — a dump, not a stream', () => {
    render(<TourChatbotView />);

    // Right up to the end of the pause, nothing has streamed.
    tick(1499);
    expect(document.body.textContent).not.toContain('count_mismatches');

    tick(1);
    tick(1);
    // The beginning and the end of the long answer are present simultaneously,
    // the moment it appears: one complete message, no gradual streaming.
    const body = document.body.textContent ?? '';
    expect(body).toContain('separate the problem into clear rules');
    expect(body).toContain('compact Python idioms');
  });

  it('renders the answer as markdown: table and highlighted code blocks', () => {
    render(<TourChatbotView />);
    playToAnswer();
    expect(document.querySelector('.chat-messages table')).not.toBeNull();
    expect(document.querySelector('.chat-messages pre code')).not.toBeNull();
  });

  it('never advances the tour on its own — the visitor proceeds when ready', () => {
    render(<TourChatbotView />);
    playToAnswer();
    // The reflection modal is popped by the tour's Proceed control, not by a
    // timer: a modal landing over the answer would cut the reading short.
    tick(30000);
    expect(mockAdvance).not.toHaveBeenCalled();
  });

  it('does not scroll the transcript when the answer lands', () => {
    const { container } = render(<TourChatbotView />);
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollHeight', { value: 5000, configurable: true });
    Object.defineProperty(el, 'scrollTop', {
      get: () => 0,
      set: () => { scrollTopSets += 1; },
      configurable: true,
    });
    playToAnswer();
    // The wall-of-text answer arrives below the prompt the reader is still on;
    // snapping to its bottom would throw them past both.
    expect(scrollTopSets).toBe(0);
  });

  it('holds playback until the tour reaches the chatbot step', () => {
    mockStepId = 'why-intro';
    render(<TourChatbotView />);
    tick(20000);
    expect(document.body.textContent).not.toContain(WHY_MIRA_USER_PROMPT.slice(0, 20));
    expect(mockAdvance).not.toHaveBeenCalled();
  });

  it('reads as a generic chatbot, not MIRA: no MIRA branding, no live text input', () => {
    render(<TourChatbotView />);
    playToAnswer();
    expect(document.body.textContent).not.toMatch(/MIRA/);
    // The input bar is decorative only — there is no real editable field.
    expect(screen.queryByRole('textbox')).toBeNull();
  });
});

describe('TourChatbotView — a scene the tour has already played', () => {
  // The reflection modals sit over this scene. Stepping back onto one must restore
  // the wall of text they are talking about, not an empty transcript.
  it('mounts showing the finished answer on the reflection steps', () => {
    mockStepId = 'why-reflection';
    render(<TourChatbotView />);
    expect(document.body.textContent).toContain('count_mismatches');
  });
});
