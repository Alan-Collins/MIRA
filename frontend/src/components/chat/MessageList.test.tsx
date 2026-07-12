import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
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
  it('renders nothing when entries array is empty', () => {
    const { container } = render(<MessageList entries={[]} />);
    expect(container.querySelector('.chat-messages')?.children).toHaveLength(0);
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

  // Appending a message (a user send, or the start of a peer reply) should bring
  // the top of that new message to the top of the viewport.
  it('scrolls a newly appended message to the top of the viewport', () => {
    const { rerender } = render(<MessageList entries={[chatEntry('1', 'a')]} />);
    scrollIntoView.mockClear();
    rerender(<MessageList entries={[chatEntry('1', 'a'), chatEntry('2', 'b')]} />);
    expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start' });
  });

  // A streaming delta grows the last entry's text but does not add an entry — the
  // view must not be dragged around while the reader is reading.
  it('does not scroll when the last message grows (streaming delta)', () => {
    const { rerender, container } = render(
      <MessageList entries={[chatEntry('1', 'a'), chatEntry('2', 'hel')]} />,
    );
    const el = container.querySelector('.chat-messages') as HTMLElement;
    let scrollTopSets = 0;
    Object.defineProperty(el, 'scrollTop', {
      get: () => 0,
      set: () => { scrollTopSets += 1; },
      configurable: true,
    });
    scrollIntoView.mockClear();
    rerender(<MessageList entries={[chatEntry('1', 'a'), chatEntry('2', 'hello world')]} />);
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(scrollTopSets).toBe(0);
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
