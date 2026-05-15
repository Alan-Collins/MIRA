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

  it('preserves the hourly-bar-chart wrapper class for styling', () => {
    const { container } = render(<HourlyActiveBar data={makeData()} />);
    expect(container.querySelector('.hourly-bar-chart')).toBeInTheDocument();
  });

  it('shows hour-axis labels at every 6 hours', () => {
    const { container } = render(<HourlyActiveBar data={makeData({ 10: 3 })} />);
    const text = container.textContent ?? '';
    expect(text).toContain('00h');
    expect(text).toContain('06h');
    expect(text).toContain('12h');
    expect(text).toContain('18h');
  });

  it('does not render hour labels at non-6-multiple ticks', () => {
    const { container } = render(<HourlyActiveBar data={makeData()} />);
    const text = container.textContent ?? '';
    expect(text).not.toContain('07h');
    expect(text).not.toContain('11h');
    expect(text).not.toContain('17h');
  });

  it('renders one bar layer per non-zero data point', () => {
    const data = makeData({ 10: 3, 14: 5 });
    const { container } = render(<HourlyActiveBar data={data} />);
    // Recharts renders one `.recharts-bar-rectangle` per visible data point.
    const bars = container.querySelectorAll('.recharts-bar-rectangle');
    expect(bars.length).toBe(2);
  });

  it('renders no bar layers when all data is zero', () => {
    const { container } = render(<HourlyActiveBar data={makeData()} />);
    const bars = container.querySelectorAll('.recharts-bar-rectangle');
    expect(bars.length).toBe(0);
  });
});
