import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { ConnectionBanner } from './ConnectionBanner';

// Mirror the grace period used by the component.
const DELAY = 600;

describe('ConnectionBanner', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('renders nothing when connected', () => {
    const { container } = render(<ConnectionBanner status="connected" />);
    expect(container).toBeEmptyDOMElement();
  });

  it('does not flash the banner during the initial connect', () => {
    render(<ConnectionBanner status="connecting" />);
    // Nothing is shown before the grace period elapses — the normal connect
    // finishes well inside this window, so the banner never appears.
    expect(screen.queryByRole('status')).toBeNull();
    act(() => { vi.advanceTimersByTime(DELAY - 1); });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('stays hidden when the connection establishes before the grace period', () => {
    const { rerender } = render(<ConnectionBanner status="connecting" />);
    act(() => { vi.advanceTimersByTime(300); });
    rerender(<ConnectionBanner status="connected" />);
    act(() => { vi.advanceTimersByTime(DELAY); });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('shows the banner once a non-connected status persists past the grace period', () => {
    render(<ConnectionBanner status="disconnected" />);
    expect(screen.queryByRole('status')).toBeNull();
    act(() => { vi.advanceTimersByTime(DELAY); });
    expect(screen.getByRole('status')).toHaveTextContent(/reconnecting to mira/i);
  });

  it('stays visible without flicker across the reconnect oscillation', () => {
    const { rerender } = render(<ConnectionBanner status="disconnected" />);
    act(() => { vi.advanceTimersByTime(DELAY); });
    expect(screen.getByRole('status')).toBeInTheDocument();
    // A reconnect attempt briefly flips status to 'connecting' before it may
    // drop again — the banner must remain shown the whole time, no flicker.
    rerender(<ConnectionBanner status="connecting" />);
    expect(screen.getByRole('status')).toBeInTheDocument();
    rerender(<ConnectionBanner status="disconnected" />);
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('hides immediately when the connection is restored', () => {
    const { rerender } = render(<ConnectionBanner status="disconnected" />);
    act(() => { vi.advanceTimersByTime(DELAY); });
    expect(screen.getByRole('status')).toBeInTheDocument();
    rerender(<ConnectionBanner status="connected" />);
    expect(screen.queryByRole('status')).toBeNull();
  });
});
