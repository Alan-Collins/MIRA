import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ChatPanel } from './ChatPanel';
import type { ChatEntry } from '../../hooks/useChatHistory';

const ENTRIES: ChatEntry[] = [
  { kind: 'chat', id: '1', role: 'user', senderName: 'You', text: 'hi', ts: '2026-06-15T10:00:00Z' },
];

describe('ChatPanel — retry bar', () => {
  it('hides the retry bar when onRetry is not provided', () => {
    render(<ChatPanel convId="c1" entries={ENTRIES} onSend={() => {}} />);
    expect(screen.queryByRole('button', { name: /retry last message/i })).not.toBeInTheDocument();
  });

  it('shows the retry bar and invokes onRetry when clicked', async () => {
    const onRetry = vi.fn();
    render(<ChatPanel convId="c1" entries={ENTRIES} onSend={() => {}} onRetry={onRetry} />);
    const btn = screen.getByRole('button', { name: /retry last message/i });
    await userEvent.click(btn);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('hides the retry bar when onRetry is null', () => {
    render(<ChatPanel convId="c1" entries={ENTRIES} onSend={() => {}} onRetry={null} />);
    expect(screen.queryByRole('button', { name: /retry last message/i })).not.toBeInTheDocument();
  });
});
