import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { ActivityTrendChart, type ActivityTrendPoint } from './ActivityTrendChart';

const FIXTURE: ActivityTrendPoint[] = [
  { date: '2026-05-01', active_users: 4, sessions_engaged: 6, messages: 41 },
  { date: '2026-05-02', active_users: 0, sessions_engaged: 0, messages: 0 },
  { date: '2026-05-03', active_users: 7, sessions_engaged: 11, messages: 83 },
];

describe('ActivityTrendChart', () => {
  it('renders an SVG when data is provided', () => {
    const { container } = render(
      <ActivityTrendChart data={FIXTURE} dataKey="messages" label="Messages" />,
    );
    expect(container.querySelector('svg')).toBeInTheDocument();
  });

  it('keeps the wrapper class the stylesheet targets', () => {
    const { container } = render(
      <ActivityTrendChart data={FIXTURE} dataKey="messages" label="Messages" />,
    );
    expect(container.querySelector('.activity-trend-chart')).toBeInTheDocument();
  });

  it('shows a loading state while data is null', () => {
    render(<ActivityTrendChart data={null} dataKey="active_users" label="Active students" />);
    expect(screen.getByText(/loading/i)).toBeInTheDocument();
  });

  it('shows an empty state when the window holds no days', () => {
    render(<ActivityTrendChart data={[]} dataKey="active_users" label="Active students" />);
    expect(screen.getByText(/no activity/i)).toBeInTheDocument();
  });

  it('draws a zero-filled day rather than treating it as missing', () => {
    // The backend zero-fills quiet days; a gap and a zero are different claims.
    const { container } = render(
      <ActivityTrendChart data={FIXTURE} dataKey="active_users" label="Active students" />,
    );
    const dots = container.querySelectorAll('.recharts-line-dot');
    expect(dots.length).toBe(3);
  });

  it('plots the series it was asked for', () => {
    const { container } = render(
      <ActivityTrendChart data={FIXTURE} dataKey="sessions_engaged" label="Sessions" />,
    );
    const line = container.querySelector('.recharts-line-curve');
    expect(line).toBeInTheDocument();
    // Recharts scales the y-axis to the plotted key, so the axis ticks are the
    // cheapest proof the right series was read: sessions top out at 11, not 83.
    expect(container.textContent).not.toContain('83');
  });
});
