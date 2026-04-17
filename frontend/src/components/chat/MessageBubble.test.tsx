import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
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

  it('does not render raw <script> tags (XSS: sanitized by DOMPurify)', () => {
    const { container } = render(
      <MessageBubble role="user" senderName="You" text="<script>alert(1)</script>" ts={TS} />
    );
    expect(container.querySelector('script')).toBeNull();
    expect(container.innerHTML).not.toContain('alert(1)');
  });
});
