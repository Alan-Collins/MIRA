import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MessageList } from './MessageList';
import type { ChatEntry } from '../../hooks/useChatHistory';

const chatEntry = (id: string, text: string): ChatEntry => ({
  kind: 'chat',
  id,
  role: 'peer',
  senderName: 'TA',
  text,
  ts: '2024-01-01T12:00:00.000Z',
});

const systemEntry = (id: string, text: string): ChatEntry => ({
  kind: 'system',
  id,
  text,
});

describe('MessageList rendering', () => {
  it('renders no message rows when entries array is empty', () => {
    const { container } = render(<MessageList entries={[]} />);
    expect(container.querySelectorAll('.msg-row, .msg-system, .msg-marker')).toHaveLength(0);
  });

  it('renders a MessageBubble (msg-row) for each chat entry', () => {
    const { container } = render(
      <MessageList entries={[chatEntry('1', 'hello'), chatEntry('2', 'world')]} />
    );
    expect(container.querySelectorAll('.msg-row')).toHaveLength(2);
  });

  it('renders a SystemMessage (msg-system) for each system entry', () => {
    const { container } = render(
      <MessageList entries={[systemEntry('1', 'notice'), systemEntry('2', 'alert')]} />
    );
    expect(container.querySelectorAll('.msg-system')).toHaveLength(2);
  });

  it('renders mixed entry kinds in the correct order', () => {
    render(
      <MessageList
        entries={[
          chatEntry('1', 'first chat'),
          systemEntry('2', 'system notice'),
          chatEntry('3', 'second chat'),
        ]}
      />
    );
    const all = screen.getAllByText(/first chat|system notice|second chat/);
    expect(all[0].textContent).toContain('first chat');
    expect(all[1].textContent).toContain('system notice');
    expect(all[2].textContent).toContain('second chat');
  });
});

describe('MessageList — popup marker', () => {
  const markerEntry: ChatEntry = { kind: 'marker', id: 'm1', popupConvId: 'mentor-pop-9', ts: 't1' };

  it('renders a clickable "consulted your mentor" notice and calls onMarkerClick', async () => {
    const user = userEvent.setup();
    const onMarkerClick = vi.fn();
    render(<MessageList entries={[markerEntry]} onMarkerClick={onMarkerClick} />);
    await user.click(screen.getByRole('button', { name: /consulted your mentor/i }));
    expect(onMarkerClick).toHaveBeenCalledWith('mentor-pop-9');
  });
});

describe('MessageList — message click', () => {
  it('calls onMessageClick with the entry ts when a peer message is clicked', async () => {
    const user = userEvent.setup();
    const onMessageClick = vi.fn();
    const entry = chatEntry('1', 'hello');
    render(<MessageList entries={[entry]} onMessageClick={onMessageClick} />);
    await user.click(screen.getByText(/hello/i));
    expect(onMessageClick).toHaveBeenCalledWith('2024-01-01T12:00:00.000Z');
  });

  it('applies selected class to the bubble whose ts matches selectedTs', () => {
    const e1: ChatEntry = { kind: 'chat', id: '1', role: 'peer', senderName: 'TA', text: 'hello', ts: '2024-01-01T12:00:00.000Z' };
    const e2: ChatEntry = { kind: 'chat', id: '2', role: 'peer', senderName: 'TA', text: 'world', ts: '2024-01-01T12:00:01.000Z' };
    const { container } = render(
      <MessageList entries={[e1, e2]} selectedTs="2024-01-01T12:00:00.000Z" />,
    );
    const rows = container.querySelectorAll('.msg-row');
    expect(rows[0]).toHaveClass('selected');
    expect(rows[1]).not.toHaveClass('selected');
  });
});

const userEntry = (id: string, text: string): ChatEntry => ({
  kind: 'chat',
  id,
  role: 'user',
  senderName: 'You',
  text,
  ts: '2024-01-01T12:00:00.000Z',
});

// Stub the layout metrics the scroll logic reads, which jsdom always reports as 0.
// `replyBottom` (the end of the message content) is the spacer's offsetTop.
function stubMetrics(
  el: HTMLElement,
  { clientHeight, replyBottom }: { clientHeight: number; replyBottom: number },
) {
  Object.defineProperty(el, 'clientHeight', { value: clientHeight, configurable: true });
  const spacer = el.querySelector('.chat-scroll-spacer') as HTMLElement;
  Object.defineProperty(spacer, 'offsetTop', { value: replyBottom, configurable: true });
}

describe('MessageList auto-scroll', () => {
  let scrollIntoView: ReturnType<typeof vi.fn>;
  let originalScrollIntoView: typeof Element.prototype.scrollIntoView;

  beforeEach(() => {
    originalScrollIntoView = Element.prototype.scrollIntoView;
    scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
  });

  afterEach(() => {
    Element.prototype.scrollIntoView = originalScrollIntoView;
  });

  // On the first population of the list (mount or history load) we want to land
  // at the latest message, matching the previous jump-to-bottom behavior.
  it('jumps to the bottom on initial history load', () => {
    const { rerender, container } = render(<MessageList entries={[]} />);
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTop = 0;
    Object.defineProperty(el, 'scrollHeight', { value: 800, configurable: true });
    Object.defineProperty(el, 'scrollTop', {
      get: () => scrollTop,
      set: (v: number) => { scrollTop = v; },
      configurable: true,
    });
    rerender(<MessageList entries={[chatEntry('1', 'a'), chatEntry('2', 'b')]} />);
    expect(scrollTop).toBe(800);
    expect(scrollIntoView).not.toHaveBeenCalled();
  });

  // The turn anchor: when the student sends, bring the top of their message to the
  // top of the viewport so the reply that follows reads from its beginning.
  it('scrolls a newly appended user message to the top of the viewport', () => {
    const { rerender } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    scrollIntoView.mockClear();
    rerender(<MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'b')]} />);
    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' });
  });

  // The peer reply must NOT re-anchor — it appears just below the pinned prompt.
  // With the reader parked at the top (not at the bottom), nothing should move.
  it('does not re-anchor or chase when a peer reply is appended below the prompt', () => {
    const { rerender, container } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    // Send: anchors the prompt to the top, leaving the reader away from the bottom.
    rerender(<MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q')]} />);
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollTop', {
      get: () => 0,
      set: () => { scrollTopSets += 1; },
      configurable: true,
    });
    scrollIntoView.mockClear();
    // Peer reply begins streaming in.
    rerender(
      <MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q'), chatEntry('3', 'hi')]} />,
    );
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(scrollTopSets).toBe(0);
  });

  // A streaming delta grows the last entry's text but does not add an entry. While
  // the reader has scrolled up (is not pinned to the bottom), the view stays put.
  it('does not chase a streaming delta when the reader has scrolled up', () => {
    const { rerender, container } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    rerender(<MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q')]} />);
    rerender(
      <MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q'), chatEntry('3', 'hel')]} />,
    );
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollTop', {
      get: () => 0,
      set: () => { scrollTopSets += 1; },
      configurable: true,
    });
    scrollIntoView.mockClear();
    rerender(
      <MessageList
        entries={[chatEntry('1', 'a'), userEntry('2', 'q'), chatEntry('3', 'hello world')]}
      />,
    );
    expect(scrollTopSets).toBe(0);
  });

  // Recomputing the tail runway on an append must not shrink the scrollable area,
  // even transiently: a real browser clamps scrollTop to the new maximum during the
  // forced layout, dropping the anchored prompt so the content end lands at the
  // viewport bottom. This test emulates that clamping on every spacer resize.
  it('keeps the anchored prompt in place while the tail runway is recomputed', () => {
    const { rerender, container } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    // Send: anchors the prompt (row offsetTop 400) to the top of the viewport.
    rerender(<MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q')]} />);
    const el = container.querySelector('.chat-messages') as HTMLElement;
    const spacer = container.querySelector('.chat-scroll-spacer') as HTMLElement;
    const userRow = container.querySelector('.msg-row.user') as HTMLElement;
    const clientHeight = 300;
    const contentEnd = 500; // end of messages; the spacer's top edge
    Object.defineProperty(el, 'clientHeight', { value: clientHeight, configurable: true });
    Object.defineProperty(spacer, 'offsetTop', { value: contentEnd, configurable: true });
    Object.defineProperty(userRow, 'offsetTop', { value: 400, configurable: true });
    let scrollTop = 400; // anchored: prompt top at viewport top
    Object.defineProperty(el, 'scrollTop', {
      get: () => scrollTop,
      set: (v: number) => { scrollTop = v; },
      configurable: true,
    });
    // Emulate browser layout: every spacer height change re-clamps scrollTop to the
    // new maximum (scrollHeight - clientHeight), exactly as a real reflow does.
    let minHeight = spacer.style.minHeight;
    Object.defineProperty(spacer.style, 'minHeight', {
      get: () => minHeight,
      set: (v: string) => {
        minHeight = v;
        const maxScrollTop = Math.max(0, contentEnd + parseFloat(v) - clientHeight);
        scrollTop = Math.min(scrollTop, maxScrollTop);
      },
      configurable: true,
    });
    // The AI's reply arrives below the anchored prompt.
    rerender(
      <MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q'), chatEntry('3', 'hi')]} />,
    );
    expect(scrollTop).toBe(400);
  });

  // In the browser, the programmatic scrollIntoView that anchors the prompt fires a
  // scroll event. Re-evaluating "pinned to the bottom" on that event must not count
  // the reader as pinned while the reply's end sits far ABOVE the viewport bottom —
  // otherwise the next AI entry (tool notice or reply) snaps the view back down.
  it('stays anchored when a scroll event fires with the reply end above the fold', () => {
    const { rerender, container } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    // Send: anchors the prompt to the top of the viewport.
    rerender(<MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q')]} />);
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTop = 400; // prompt anchored at top; viewport bottom = 400 + 300 = 700
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollTop', {
      get: () => scrollTop,
      set: (v: number) => { scrollTopSets += 1; scrollTop = v; },
      configurable: true,
    });
    // Reply end (500) is 200px above the viewport bottom (700) — reader is at the top
    // of the turn, with reserved runway below.
    stubMetrics(el, { clientHeight: 300, replyBottom: 500 });
    // The scroll event the browser fires after the anchoring scrollIntoView.
    fireEvent.scroll(el);
    scrollIntoView.mockClear();
    // The AI's first entry arrives (e.g. a tool-use notice, then the reply).
    rerender(
      <MessageList
        entries={[chatEntry('1', 'a'), userEntry('2', 'q'), systemEntry('3', 'using a tool')]}
      />,
    );
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(scrollTopSets).toBe(0);
  });

  // If the reader is pinned to the bottom (watching the newest text appear), a
  // streaming delta should follow so the reply's bottom stays in view.
  it('follows a streaming delta when the reader is pinned to the bottom', () => {
    const { rerender, container } = render(
      <MessageList entries={[chatEntry('1', 'streaming')]} />,
    );
    // Mount lands at the bottom, so the reader starts pinned. Stub the metrics so
    // the reply overflows and following resolves to a concrete scrollTop target.
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTop = 0;
    Object.defineProperty(el, 'scrollTop', {
      get: () => scrollTop,
      set: (v: number) => { scrollTop = v; },
      configurable: true,
    });
    stubMetrics(el, { clientHeight: 200, replyBottom: 500 });
    rerender(<MessageList entries={[chatEntry('1', 'streaming a much longer reply now')]} />);
    // replyBottom(500) - clientHeight(200) = 300
    expect(scrollTop).toBe(300);
  });
});

describe('MessageList — hold scroll', () => {
  let scrollIntoView: ReturnType<typeof vi.fn>;
  let originalScrollIntoView: typeof Element.prototype.scrollIntoView;

  beforeEach(() => {
    originalScrollIntoView = Element.prototype.scrollIntoView;
    scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
  });

  afterEach(() => {
    Element.prototype.scrollIntoView = originalScrollIntoView;
  });

  // The scripted chatbot scene: a wall-of-text answer lands in one go while the
  // reader is still on the prompt above it. Nothing may move the viewport.
  it('leaves the scroll position alone when a reply lands', () => {
    const { rerender, container } = render(
      <MessageList entries={[userEntry('1', 'q')]} holdScroll />,
    );
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollHeight', { value: 5000, configurable: true });
    Object.defineProperty(el, 'scrollTop', {
      get: () => 0,
      set: () => { scrollTopSets += 1; },
      configurable: true,
    });
    scrollIntoView.mockClear();
    rerender(
      <MessageList entries={[userEntry('1', 'q'), chatEntry('2', 'a very long answer')]} holdScroll />,
    );
    expect(scrollTopSets).toBe(0);
    expect(scrollIntoView).not.toHaveBeenCalled();
  });

  // Growth of the last bubble (streaming) must not chase either.
  it('leaves the scroll position alone while the last message grows', () => {
    const { rerender, container } = render(
      <MessageList entries={[userEntry('1', 'q'), chatEntry('2', 'a')]} holdScroll />,
    );
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollTop', {
      get: () => 0,
      set: () => { scrollTopSets += 1; },
      configurable: true,
    });
    rerender(
      <MessageList entries={[userEntry('1', 'q'), chatEntry('2', 'a much longer answer')]} holdScroll />,
    );
    expect(scrollTopSets).toBe(0);
  });
});

describe('MessageList — jump to latest', () => {
  it('offers a "jump to latest" control once a reply grows below the fold', async () => {
    const user = userEvent.setup();
    const { rerender } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    // Send (anchors to top, reader no longer at bottom), then a reply arrives below.
    rerender(<MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q')]} />);
    expect(screen.queryByRole('button', { name: /jump to latest/i })).not.toBeInTheDocument();
    rerender(
      <MessageList entries={[chatEntry('1', 'a'), userEntry('2', 'q'), chatEntry('3', 'reply')]} />,
    );
    const jump = screen.getByRole('button', { name: /jump to latest/i });
    await user.click(jump);
    // Clicking jumps to the newest content and dismisses the control.
    expect(screen.queryByRole('button', { name: /jump to latest/i })).not.toBeInTheDocument();
  });
});

describe('MessageList — live region and typing indicator', () => {
  it('marks the message container as a polite live region', () => {
    render(<MessageList entries={[]} />);
    const log = document.querySelector('.chat-messages')!;
    expect(log.getAttribute('aria-live')).toBe('polite');
    expect(log.getAttribute('role')).toBe('log');
  });

  it('shows a typing indicator while the last entry is from the user', () => {
    render(
      <MessageList
        entries={[
          { kind: 'chat', id: 'e1', role: 'user', senderName: 'You', text: 'hello?', ts: 't1' },
        ]}
      />
    );
    expect(screen.getByLabelText(/waiting for reply/i)).toBeInTheDocument();
  });

  it('hides the typing indicator once a reply or system notice arrives', () => {
    const { rerender } = render(
      <MessageList
        entries={[
          { kind: 'chat', id: 'e1', role: 'user', senderName: 'You', text: 'hello?', ts: 't1' },
        ]}
      />
    );
    rerender(
      <MessageList
        entries={[
          { kind: 'chat', id: 'e1', role: 'user', senderName: 'You', text: 'hello?', ts: 't1' },
          { kind: 'chat', id: 'e2', role: 'peer', senderName: 'Mentor', text: 'hi!', ts: 't2' },
        ]}
      />
    );
    expect(screen.queryByLabelText(/waiting for reply/i)).not.toBeInTheDocument();

    rerender(
      <MessageList
        entries={[
          { kind: 'chat', id: 'e1', role: 'user', senderName: 'You', text: 'x', ts: 't1' },
          { kind: 'system', id: 'e3', text: 'Please wait a moment.' },
        ]}
      />
    );
    expect(screen.queryByLabelText(/waiting for reply/i)).not.toBeInTheDocument();
  });

  it('keeps the typing indicator visible after a pending tool-use notice', () => {
    render(
      <MessageList
        entries={[
          { kind: 'chat', id: 'e1', role: 'user', senderName: 'You', text: 'x', ts: 't1' },
          { kind: 'system', id: 'e2', text: 'using a_tool to do the thing', pending: true },
        ]}
      />
    );
    // The AI called a tool and is still composing its reply — the indicator stays up.
    expect(screen.getByLabelText(/waiting for reply/i)).toBeInTheDocument();
  });
});

describe('MessageList — a streaming reply leaves the other bubbles alone', () => {
  const at = (id: string, text: string, ts: string): ChatEntry => ({
    kind: 'chat', id, role: 'peer', senderName: 'TA', text, ts,
  });

  function bodies(container: HTMLElement) {
    return Array.from(container.querySelectorAll('.msg-bubble')).map(b => b.firstElementChild);
  }

  it('rebuilds only the bubble whose text grew', () => {
    const earlier = [
      at('1', 'first answer', '2024-01-01T12:00:00.000Z'),
      at('2', 'second answer', '2024-01-01T12:00:01.000Z'),
    ];
    const { container, rerender } = render(
      <MessageList entries={[...earlier, at('3', 'str', '2024-01-01T12:00:02.000Z')]} />,
    );
    const before = bodies(container);

    rerender(<MessageList entries={[...earlier, at('3', 'stream', '2024-01-01T12:00:02.000Z')]} />);

    const after = bodies(container);
    expect(after[0]).toBe(before[0]);
    expect(after[1]).toBe(before[1]);
    expect(after[2]).not.toBe(before[2]);
  });

  it('touches nothing at all when the list re-renders with the same entries', () => {
    const entries = [
      at('1', 'first answer', '2024-01-01T12:00:00.000Z'),
      at('2', 'second answer', '2024-01-01T12:00:01.000Z'),
    ];
    const { container, rerender } = render(<MessageList entries={entries} />);
    const before = bodies(container);

    rerender(<MessageList entries={[...entries]} />);

    // Identity, not deep equality: a rebuilt node looks the same but is a
    // different node, which is exactly the bug.
    bodies(container).forEach((node, i) => expect(node).toBe(before[i]));
  });
});
