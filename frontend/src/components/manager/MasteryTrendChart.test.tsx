import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MasteryTrendChart, type MasteryTrend } from './MasteryTrendChart';

const TREND: MasteryTrend = {
  possible_pairs: 40,
  points: [
    { date: '2026-08-09', mastered_total: 0, newly_mastered: 0, misconceptions_raised: 0 },
    { date: '2026-08-10', mastered_total: 6, newly_mastered: 6, misconceptions_raised: 2 },
    { date: '2026-08-11', mastered_total: 6, newly_mastered: 0, misconceptions_raised: 1 },
    { date: '2026-08-12', mastered_total: 11, newly_mastered: 5, misconceptions_raised: 0 },
  ],
};

describe('MasteryTrendChart', () => {
  it('draws the series', () => {
    const { container } = render(<MasteryTrendChart trend={TREND} />);
    expect(container.querySelectorAll('svg').length).toBeGreaterThan(0);
  });

  // A rising line says nothing without the total it climbs toward.
  it('states where the cohort has got to against what there is to get', () => {
    render(<MasteryTrendChart trend={TREND} />);
    expect(screen.getByText('11 of 40')).toBeInTheDocument();
    expect(screen.getByText(/student.objective pairs mastered/i)).toBeInTheDocument();
  });

  // Two series in one frame, so identity can never be colour alone.
  it('names both daily series in a legend', () => {
    render(<MasteryTrendChart trend={TREND} />);
    const legend = screen.getByRole('list', { name: 'Series' });
    expect(within(legend).getByText('Newly mastered')).toBeInTheDocument();
    expect(within(legend).getByText('Misconceptions raised')).toBeInTheDocument();
  });

  it('offers the same numbers as a table, for anyone the colours fail', () => {
    render(<MasteryTrendChart trend={TREND} />);
    const table = screen.getByRole('table', { name: /mastery over time/i });
    expect(within(table).getByText('2026-08-12')).toBeInTheDocument();
  });

  it('says so when there is nothing to plot yet', () => {
    render(<MasteryTrendChart trend={{ possible_pairs: 0, points: [] }} />);
    expect(screen.getByText(/No mastery recorded yet/)).toBeInTheDocument();
  });

  it('renders while the series is still loading', () => {
    render(<MasteryTrendChart trend={null} />);
    expect(screen.getByText(/Loading/)).toBeInTheDocument();
  });
});
