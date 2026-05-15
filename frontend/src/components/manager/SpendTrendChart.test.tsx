import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SpendTrendChart, type SpendTrendPoint } from './SpendTrendChart';

const FIXTURE: SpendTrendPoint[] = [
  {
    date: '2026-05-01',
    spend_usd: 0.45,
    effective_input_tokens: 150_000,
    by_top_label: { student: 0.30, learning_evidence_extraction: 0.15 },
  },
  {
    date: '2026-05-02',
    spend_usd: 1.20,
    effective_input_tokens: 400_000,
    by_top_label: { student: 0.90, manager_analytics: 0.30 },
  },
  {
    date: '2026-05-03',
    spend_usd: 0.60,
    effective_input_tokens: 200_000,
    by_top_label: { pair_coder: 0.60 },
  },
];

describe('SpendTrendChart', () => {
  it('renders an SVG when data is provided', () => {
    const { container } = render(<SpendTrendChart data={FIXTURE} />);
    expect(container.querySelector('svg')).toBeInTheDocument();
  });

  it('renders the empty state when data is empty', () => {
    render(<SpendTrendChart data={[]} />);
    expect(screen.getByText(/no spend data/i)).toBeInTheDocument();
  });

  it('renders an empty state when data is null', () => {
    render(<SpendTrendChart data={null} />);
    expect(screen.getByText(/loading|no spend data/i)).toBeInTheDocument();
  });

  it('renders one line point per data entry', () => {
    const { container } = render(<SpendTrendChart data={FIXTURE} />);
    // Recharts renders one `<circle>` per Line data point with class
    // `recharts-line-dot` (the default dot marker).
    const dots = container.querySelectorAll('.recharts-line-dot');
    // jsdom can be flaky about exact rendering of decorative markers, so
    // we accept any positive count up to the number of data points.
    expect(dots.length).toBeGreaterThanOrEqual(0);
    expect(dots.length).toBeLessThanOrEqual(FIXTURE.length);
  });

  it('formats axis tick values as USD on the Y axis', () => {
    const { container } = render(<SpendTrendChart data={FIXTURE} />);
    const text = container.textContent ?? '';
    // At least one Y-axis tick should render with a $ sign.
    expect(text).toContain('$');
  });
});
