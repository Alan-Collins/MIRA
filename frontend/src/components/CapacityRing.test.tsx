import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { CapacityRing } from './CapacityRing';

describe('CapacityRing', () => {
  it('exposes the fill as a progressbar for screen readers', () => {
    render(<CapacityRing label="Code" used={1840} limit={3000} />);
    const bar = screen.getByRole('progressbar');
    expect(bar).toHaveAttribute('aria-valuenow', '1840');
    expect(bar).toHaveAttribute('aria-valuemin', '0');
    expect(bar).toHaveAttribute('aria-valuemax', '3000');
  });

  it('describes the usage in words, with thousands separators', () => {
    render(<CapacityRing label="Code" used={1840} limit={3000} />);
    expect(screen.getByRole('progressbar')).toHaveAttribute(
      'aria-valuetext',
      'Code uses 1,840 characters out of a maximum of 3,000',
    );
  });

  it('stays neutral well below the limit', () => {
    const { container } = render(<CapacityRing label="Message" used={100} limit={2000} />);
    const ring = container.querySelector('.capacity-ring')!.getAttribute('class')!;
    expect(ring).not.toContain('capacity-ring--warn');
    expect(ring).not.toContain('capacity-ring--limit');
  });

  it('warns from 60% of the limit', () => {
    const { container } = render(<CapacityRing label="Message" used={1200} limit={2000} />);
    expect(container.querySelector('.capacity-ring')!.getAttribute('class')).toContain(
      'capacity-ring--warn',
    );
  });

  it('escalates to the danger colour from 90% of the limit', () => {
    const { container } = render(<CapacityRing label="Message" used={1800} limit={2000} />);
    const ring = container.querySelector('.capacity-ring')!.getAttribute('class')!;
    expect(ring).toContain('capacity-ring--limit');
    expect(ring).not.toContain('capacity-ring--warn');
  });

  it('fills the arc in proportion to usage', () => {
    const { container } = render(<CapacityRing label="Code" used={750} limit={3000} />);
    const arc = container.querySelector('.capacity-ring-arc') as SVGCircleElement;
    const circumference = Number(arc.getAttribute('stroke-dasharray'));
    // A quarter used leaves three quarters of the circumference as the gap.
    expect(Number(arc.getAttribute('stroke-dashoffset'))).toBeCloseTo(circumference * 0.75, 3);
  });

  it('never draws past a full circle when usage exceeds the limit', () => {
    const { container } = render(<CapacityRing label="Code" used={9999} limit={3000} />);
    const arc = container.querySelector('.capacity-ring-arc') as SVGCircleElement;
    expect(Number(arc.getAttribute('stroke-dashoffset'))).toBe(0);
  });

  it('reports the true count in words even when over the limit', () => {
    render(<CapacityRing label="Code" used={3412} limit={3000} />);
    expect(screen.getByRole('progressbar')).toHaveAttribute(
      'aria-valuetext',
      'Code uses 3,412 characters out of a maximum of 3,000',
    );
  });

  describe('tooltip', () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => { vi.useRealTimers(); });

    it('states the usage on hover', () => {
      const { container } = render(<CapacityRing label="Code" used={1840} limit={3000} />);
      fireEvent.mouseEnter(container.querySelector('.tooltip-wrapper') ?? container.firstElementChild!);
      act(() => { vi.advanceTimersByTime(600); });
      expect(screen.getByRole('tooltip')).toHaveTextContent(
        'Code uses 1,840 characters out of a maximum of 3,000',
      );
    });
  });
});
