import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { Tooltip } from './Tooltip';

describe('Tooltip', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('does not show tooltip text before hover', () => {
    render(<Tooltip text="Help text"><span>Trigger</span></Tooltip>);
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('shows tooltip after the delay has elapsed on hover', () => {
    render(<Tooltip text="Help text" delay={500}><span>Trigger</span></Tooltip>);
    const wrapper = screen.getByText('Trigger').parentElement!;
    fireEvent.mouseEnter(wrapper);
    // Before delay: not visible
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    // Advance past delay
    act(() => { vi.advanceTimersByTime(500); });
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    expect(screen.getByRole('tooltip')).toHaveTextContent('Help text');
  });

  it('hides tooltip when mouse leaves', () => {
    render(<Tooltip text="Help text" delay={500}><span>Trigger</span></Tooltip>);
    const wrapper = screen.getByText('Trigger').parentElement!;
    fireEvent.mouseEnter(wrapper);
    act(() => { vi.advanceTimersByTime(500); });
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    fireEvent.mouseLeave(wrapper);
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('cancels pending tooltip if mouse leaves before delay elapses', () => {
    render(<Tooltip text="Help text" delay={500}><span>Trigger</span></Tooltip>);
    const wrapper = screen.getByText('Trigger').parentElement!;
    fireEvent.mouseEnter(wrapper);
    act(() => { vi.advanceTimersByTime(200); }); // leave before 500 ms
    fireEvent.mouseLeave(wrapper);
    act(() => { vi.advanceTimersByTime(500); }); // advance well past the original delay
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });
});
