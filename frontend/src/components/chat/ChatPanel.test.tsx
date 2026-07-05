import { describe, it, expect, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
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

  it('copies the conv id to the clipboard and confirms briefly', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    render(<ChatPanel convId="mentor-standalone-abc" entries={ENTRIES} onSend={() => {}} />);

    const badge = screen.getByRole('button', { name: /copy session id/i });
    expect(badge).toHaveTextContent('conv: mentor-standalone-abc');

    await userEvent.click(badge);

    expect(writeText).toHaveBeenCalledWith('mentor-standalone-abc');
    expect(badge).toHaveTextContent(/copied/i);
    vi.unstubAllGlobals();
  });

  it('disables the retry button for 5s after it is pressed', () => {
    vi.useFakeTimers();
    try {
      const onRetry = vi.fn();
      render(<ChatPanel convId="c1" entries={ENTRIES} onSend={() => {}} onRetry={onRetry} />);
      const btn = screen.getByRole('button', { name: /retry last message/i });

      fireEvent.click(btn);
      expect(onRetry).toHaveBeenCalledTimes(1);
      expect(btn).toBeDisabled();

      // A second click while cooling down does nothing.
      fireEvent.click(btn);
      expect(onRetry).toHaveBeenCalledTimes(1);

      // After 5s the button is enabled again.
      act(() => { vi.advanceTimersByTime(5000); });
      expect(btn).not.toBeDisabled();
      fireEvent.click(btn);
      expect(onRetry).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });
});
