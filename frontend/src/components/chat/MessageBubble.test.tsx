import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MessageBubble } from './MessageBubble';

const TS = '2024-06-15T14:30:00.000Z';

describe('MessageBubble', () => {
  it('applies "user" class to the row for user role', () => {
    const { container } = render(
      <MessageBubble role="user" senderName="You" text="hi" ts={TS} />
    );
    expect(container.querySelector('.msg-row.user')).toBeInTheDocument();
  });

  it('applies "peer" class to the row for peer role', () => {
    const { container } = render(
      <MessageBubble role="peer" senderName="TA" text="hello" ts={TS} />
    );
    expect(container.querySelector('.msg-row.peer')).toBeInTheDocument();
  });

  it('renders the senderName', () => {
    render(<MessageBubble role="user" senderName="Alice" text="hi" ts={TS} />);
    expect(screen.getByText('Alice')).toBeInTheDocument();
  });

  it('renders a formatted time (HH:MM) for a valid ISO timestamp', () => {
    const { container } = render(
      <MessageBubble role="user" senderName="You" text="hi" ts={TS} />
    );
    const timeEl = container.querySelector('.msg-time');
    expect(timeEl?.textContent).toMatch(/^\d{1,2}:\d{2}(\s?(AM|PM))?$/i);
  });

  it('renders empty string for an unparseable timestamp (no throw)', () => {
    const { container } = render(
      <MessageBubble role="user" senderName="You" text="hi" ts="not-a-date" />
    );
    // formatTime catches the error and returns '' — the element exists but is empty
    const timeEl = container.querySelector('.msg-time');
    expect(timeEl).toBeInTheDocument();
  });

  it('renders markdown — bold text appears as <strong>', () => {
    const { container } = render(
      <MessageBubble role="user" senderName="You" text="**bold**" ts={TS} />
    );
    expect(container.querySelector('.msg-bubble strong')).toBeInTheDocument();
  });

  it('calls onClick when the message row is clicked', async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<MessageBubble role="peer" senderName="TA" text="hi" ts={TS} onClick={onClick} />);
    await user.click(screen.getByText('TA'));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it('does not fire onClick when text is selected, so a copy gesture is preserved', async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    const getSelection = vi
      .spyOn(window, 'getSelection')
      .mockReturnValue({ toString: () => 'some selected text' } as unknown as Selection);
    render(<MessageBubble role="peer" senderName="TA" text="hi" ts={TS} onClick={onClick} />);
    await user.click(screen.getByText('TA'));
    expect(onClick).not.toHaveBeenCalled();
    getSelection.mockRestore();
  });

  it('applies selected class to msg-row when selected=true', () => {
    const { container } = render(
      <MessageBubble role="peer" senderName="TA" text="hi" ts={TS} selected={true} />,
    );
    expect(container.querySelector('.msg-row')).toHaveClass('selected');
  });

  it('does not apply selected class when selected=false', () => {
    const { container } = render(
      <MessageBubble role="peer" senderName="TA" text="hi" ts={TS} selected={false} />,
    );
    expect(container.querySelector('.msg-row')).not.toHaveClass('selected');
  });

  it('does not render raw <script> tags (XSS: sanitized by DOMPurify)', () => {
    const { container } = render(
      <MessageBubble role="user" senderName="You" text="<script>alert(1)</script>" ts={TS} />
    );
    expect(container.querySelector('script')).toBeNull();
    expect(container.innerHTML).not.toContain('alert(1)');
  });

  it('intercepts mira evidence links inside rendered markdown', async () => {
    const user = userEvent.setup();
    const onEvidenceLinkClick = vi.fn();

    render(
      <MessageBubble
        role="peer"
        senderName="TA"
        text="[Transcript](mira://evidence?conv_id=conv-1&user_id=7&tab=transcript)"
        ts={TS}
        onEvidenceLinkClick={onEvidenceLinkClick}
      />,
    );

    await user.click(screen.getByRole('link', { name: 'Transcript' }));

    expect(onEvidenceLinkClick).toHaveBeenCalledWith({
      convId: 'conv-1',
      userId: '7',
      tab: 'transcript',
    });
  });

  it('leaves ordinary links alone', async () => {
    const user = userEvent.setup();
    const onEvidenceLinkClick = vi.fn();

    render(
      <MessageBubble
        role="peer"
        senderName="TA"
        text="[Docs](https://example.com)"
        ts={TS}
        onEvidenceLinkClick={onEvidenceLinkClick}
      />,
    );

    const link = screen.getByRole('link', { name: 'Docs' });
    link.addEventListener('click', (event) => event.preventDefault());
    await user.click(link);

    expect(onEvidenceLinkClick).not.toHaveBeenCalled();
  });

  it('intercepts internal exercise links and launches by id', async () => {
    const user = userEvent.setup();
    const onExerciseLaunch = vi.fn();

    render(
      <MessageBubble
        role="peer"
        senderName="Mentor"
        text="Try [Fix the loop](#/exercise/42)"
        ts={TS}
        onExerciseLaunch={onExerciseLaunch}
      />,
    );

    await user.click(screen.getByRole('link', { name: 'Fix the loop' }));

    expect(onExerciseLaunch).toHaveBeenCalledWith(42);
  });

  it('does not launch on an external link', async () => {
    const user = userEvent.setup();
    const onExerciseLaunch = vi.fn();

    render(
      <MessageBubble
        role="peer"
        senderName="Mentor"
        text="[Docs](https://example.com)"
        ts={TS}
        onExerciseLaunch={onExerciseLaunch}
      />,
    );

    const link = screen.getByRole('link', { name: 'Docs' });
    link.addEventListener('click', (event) => event.preventDefault());
    await user.click(link);

    expect(onExerciseLaunch).not.toHaveBeenCalled();
  });
});

describe('MessageBubble — DOM stability across re-renders', () => {
  it('keeps the rendered markdown nodes in place when an unrelated prop changes', () => {
    const { container, rerender } = render(
      <MessageBubble role="peer" senderName="TA" text="the answer" ts={TS} selected={false} />,
    );
    const body = container.querySelector('.msg-bubble')!.firstElementChild;

    rerender(
      <MessageBubble role="peer" senderName="TA" text="the answer" ts={TS} selected={true} />,
    );

    // React 19 re-applies dangerouslySetInnerHTML whenever the prop *object*
    // changes identity, which would tear the bubble's DOM down and rebuild it —
    // collapsing any selection in it and dropping clicks mid-gesture.
    expect(container.querySelector('.msg-bubble')!.firstElementChild).toBe(body);
    expect(body!.isConnected).toBe(true);
  });

  it('rebuilds the body when the text itself changes', () => {
    const { container, rerender } = render(
      <MessageBubble role="peer" senderName="TA" text="the ans" ts={TS} />,
    );
    const body = container.querySelector('.msg-bubble')!.firstElementChild;

    rerender(<MessageBubble role="peer" senderName="TA" text="the answer" ts={TS} />);

    expect(container.querySelector('.msg-bubble')!.firstElementChild).not.toBe(body);
    expect(container.querySelector('.msg-bubble')).toHaveTextContent('the answer');
  });

  it('passes the message ts to onClick, so the list can hand it a stable callback', async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<MessageBubble role="peer" senderName="TA" text="hi" ts={TS} onClick={onClick} />);

    await user.click(screen.getByText('TA'));

    expect(onClick).toHaveBeenCalledWith(TS);
  });
});
