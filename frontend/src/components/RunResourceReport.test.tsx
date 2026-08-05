import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { RunResourceReport, type RunResources } from './RunResourceReport';

const BASE: RunResources = {
  peak_mem_mb: 128.5,
  mem_limit_mb: 512,
  mem_pct: 25.1,
  duration_ms: 2400,
  timeout_s: 12,
  time_pct: 20,
  oom_killed: false,
  warnings: [],
};

function renderReport(overrides: Partial<RunResources> = {}) {
  return render(<dl><RunResourceReport resources={{ ...BASE, ...overrides }} /></dl>);
}

describe('RunResourceReport', () => {
  it('shows each measurement against the limit it will be judged by', () => {
    renderReport();
    expect(screen.getByText('128.5 MB of 512 MB (25.1%)')).toBeInTheDocument();
    expect(screen.getByText('2.4 s of 12 s (20%)')).toBeInTheDocument();
  });

  it('reports runtime in seconds, to match the limit it is compared against', () => {
    renderReport({ duration_ms: 9000, timeout_s: 12, time_pct: 75 });
    expect(screen.getByText('9 s of 12 s (75%)')).toBeInTheDocument();
  });

  it('says a measurement is missing rather than showing it as zero', () => {
    renderReport({ peak_mem_mb: null, mem_pct: null });
    expect(screen.getByText('Not measured (limit 512 MB)')).toBeInTheDocument();
  });

  it('stays quiet when usage is comfortable', () => {
    renderReport();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('raises the backend warning as an alert', () => {
    renderReport({ warnings: ['Peak memory reached 97.7% of the 512 MB limit.'] });
    expect(screen.getByRole('alert')).toHaveTextContent('97.7% of the 512 MB limit');
  });
});
