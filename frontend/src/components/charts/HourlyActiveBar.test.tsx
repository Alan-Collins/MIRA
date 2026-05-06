import { render } from '@testing-library/react';
import { HourlyActiveBar } from './HourlyActiveBar';

function makeData(overrides: Record<number, number> = {}) {
  return Array.from({ length: 24 }, (_, hour) => ({
    hour,
    unique_users: overrides[hour] ?? 0,
  }));
}

describe('HourlyActiveBar', () => {
  it('renders an SVG element', () => {
    const { container } = render(<HourlyActiveBar data={makeData()} />);
    expect(container.querySelector('svg')).toBeInTheDocument();
  });

  it('renders non-zero-height rects for hours with data', () => {
    const data = makeData({ 10: 3, 14: 5 });
    const { container } = render(<HourlyActiveBar data={data} />);
    const rects = Array.from(container.querySelectorAll('rect.bar-rect'));
    const visibleRects = rects.filter(r => parseFloat(r.getAttribute('height') ?? '0') > 0);
    expect(visibleRects.length).toBe(2);
  });

  it('renders no visible bars when all data is zero', () => {
    const { container } = render(<HourlyActiveBar data={makeData()} />);
    const rects = Array.from(container.querySelectorAll('rect.bar-rect'));
    const visibleRects = rects.filter(r => parseFloat(r.getAttribute('height') ?? '0') > 0);
    expect(visibleRects.length).toBe(0);
  });
});
