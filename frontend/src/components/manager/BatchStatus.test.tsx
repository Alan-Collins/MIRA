import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect } from 'vitest';
import { BatchStatus, type BatchStatsResponse } from './BatchStatus';

const HEALTHY = { parked_failures: 0, queued: 0, deferred_cap: 0 };

const EMPTY: BatchStatsResponse = {
  turnaround: [],
  pending_items: [],
  histogram: [],
  health: HEALTHY,
};

function withData(overrides: Partial<BatchStatsResponse> = {}): BatchStatsResponse {
  return { ...EMPTY, ...overrides };
}

/** A histogram entry with every bin present, `counts` filling from the fast end. */
function histogram(counts: number[], failed = 0) {
  const labels = [
    '<30s', '30–60s', '1–2m', '2–5m', '5–10m', '10–30m',
    '30–60m', '1–2h', '2–5h', '5–12h', '12–24h', '24h+',
  ];
  const bins = labels.map((label, i) => ({ label, count: counts[i] ?? 0 }));
  return {
    kind: 'session_summary',
    completed: counts.reduce((a, b) => a + b, 0),
    failed,
    bins,
  };
}

describe('BatchStatus', () => {
  it('says batching is idle when no jobs have ever run', () => {
    render(<BatchStatus data={EMPTY} />);
    expect(screen.getByText(/no deferred work/i)).toBeInTheDocument();
  });

  it('points at the settings page rather than naming the raw config key', () => {
    render(<BatchStatus data={EMPTY} />);
    const empty = screen.getByText(/no deferred work/i);
    expect(empty).toHaveTextContent(/system configuration/i);
    expect(empty).not.toHaveTextContent('batch_session_summaries');
  });

  it('renders turnaround as human durations, not raw seconds', () => {
    render(
      <BatchStatus
        data={withData({
          turnaround: [
            { kind: 'session_summary', count: 12, median_seconds: 135, p90_seconds: 620, max_seconds: 3900 },
          ],
        })}
      />
    );
    expect(screen.getByText('2m 15s')).toBeInTheDocument();
    expect(screen.getByText('10m 20s')).toBeInTheDocument();
    expect(screen.getByText('1h 5m')).toBeInTheDocument();
  });

  it('shows sub-minute turnaround in seconds', () => {
    render(
      <BatchStatus
        data={withData({
          turnaround: [
            { kind: 'session_summary', count: 1, median_seconds: 42, p90_seconds: 42, max_seconds: 42 },
          ],
        })}
      />
    );
    expect(screen.getAllByText('42s').length).toBeGreaterThan(0);
  });

  it('styles its tables like every other reporting table', () => {
    // They carried a `data-table` class that no stylesheet defines, so both
    // rendered as unstyled plain text beside properly styled neighbours.
    const { container } = render(
      <BatchStatus
        data={withData({
          turnaround: [
            { kind: 'session_summary', count: 1, median_seconds: 42, p90_seconds: 42, max_seconds: 42 },
          ],
        })}
      />
    );
    expect(container.querySelector('table.reporting-table')).not.toBeNull();
    expect(container.querySelector('table.data-table')).toBeNull();
  });

  it('reports outstanding items so a backlog is visible', () => {
    render(<BatchStatus data={withData({ pending_items: [{ kind: 'session_summary', items: 7 }] })} />);
    expect(screen.getByText(/7/)).toBeInTheDocument();
  });

  it('flags a p90 approaching the 24h contractual window', () => {
    render(
      <BatchStatus
        data={withData({
          turnaround: [
            { kind: 'session_summary', count: 5, median_seconds: 300, p90_seconds: 80000, max_seconds: 86000 },
          ],
        })}
      />
    );
    expect(screen.getByRole('status')).toHaveTextContent(/24h/i);
  });

  it('does not warn when turnaround is healthy', () => {
    render(
      <BatchStatus
        data={withData({
          turnaround: [
            { kind: 'session_summary', count: 5, median_seconds: 60, p90_seconds: 120, max_seconds: 300 },
          ],
        })}
      />
    );
    expect(screen.queryByRole('status')).toBeNull();
  });
});

describe('BatchStatus — summarisation health', () => {
  it('says so plainly when nothing is stuck', () => {
    render(<BatchStatus data={withData({ turnaround: [
      { kind: 'session_summary', count: 1, median_seconds: 42, p90_seconds: 42, max_seconds: 42 },
    ] })} />);
    expect(screen.getByText(/no sessions are stuck/i)).toBeInTheDocument();
  });

  it('surfaces only the states a manager can act on', () => {
    render(
      <BatchStatus
        data={withData({ health: { parked_failures: 3, queued: 2, deferred_cap: 1 } })}
      />
    );
    const health = screen.getByTestId('summarisation-health');
    expect(health).toHaveTextContent(/3 sessions? failed/i);
    expect(health).toHaveTextContent(/2 queued/i);
    expect(health).toHaveTextContent(/1 paused/i);
  });

  it('omits a state that is at zero rather than listing a row of noise', () => {
    render(
      <BatchStatus
        data={withData({ health: { parked_failures: 2, queued: 0, deferred_cap: 0 } })}
      />
    );
    const health = screen.getByTestId('summarisation-health');
    expect(health).toHaveTextContent(/2 sessions? failed/i);
    expect(health).not.toHaveTextContent(/queued/i);
    expect(health).not.toHaveTextContent(/paused/i);
  });
});

describe('BatchStatus — turnaround histogram', () => {
  it('lists the individual observations below the histogram threshold', () => {
    // A twelve-bin chart of three observations is one bar and eleven gaps; the
    // raw values say strictly more at that sample size.
    render(<BatchStatus data={withData({ histogram: [histogram([1, 1, 1])] })} />);
    expect(screen.getByTestId('turnaround-samples')).toBeInTheDocument();
    expect(screen.queryByTestId('turnaround-histogram')).toBeNull();
  });

  it('draws the histogram once there are enough completed batches', () => {
    render(<BatchStatus data={withData({ histogram: [histogram([10, 8, 2, 1])] })} />);
    expect(screen.getByTestId('turnaround-histogram')).toBeInTheDocument();
  });

  it('offers a log scale for a distribution that spans orders of magnitude', async () => {
    const user = userEvent.setup();
    render(<BatchStatus data={withData({ histogram: [histogram([100, 8, 2, 1, 1, 1])] })} />);

    const toggle = screen.getByRole('checkbox', { name: /log scale/i });
    expect(toggle).not.toBeChecked();
    await user.click(toggle);
    expect(toggle).toBeChecked();
  });

  it('counts failed batches separately from slow ones', () => {
    // A long run finished and needs nothing; an expired batch needs
    // resubmitting. They must never share a bar.
    render(<BatchStatus data={withData({ histogram: [histogram([10, 8, 2, 1], 2)] })} />);
    const summary = screen.getByTestId('turnaround-outcome');
    expect(summary).toHaveTextContent(/21 batches completed/i);
    expect(summary).toHaveTextContent(/2 (produced no results|failed)/i);
  });

  it('says nothing about failures when there were none', () => {
    render(<BatchStatus data={withData({ histogram: [histogram([10, 8, 2, 1])] })} />);
    expect(screen.getByTestId('turnaround-outcome')).not.toHaveTextContent(/no results/i);
  });
});

describe('BatchStatus — degraded payloads', () => {
  it('renders rather than crashing when the endpoint returned nothing usable', () => {
    // A reporting panel must not blank the page because one endpoint failed.
    render(<BatchStatus data={{} as BatchStatsResponse} />);
    expect(screen.getByText(/no deferred work/i)).toBeInTheDocument();
  });

  it('tolerates a health block the server did not send', () => {
    render(<BatchStatus data={{ turnaround: [], pending_items: [], histogram: [] } as unknown as BatchStatsResponse} />);
    expect(screen.getByText(/no deferred work/i)).toBeInTheDocument();
  });
});

describe('BatchStatus — pending items', () => {
  it('names the pipeline without underscores', () => {
    render(<BatchStatus data={withData({ pending_items: [{ kind: 'session_summary', items: 2 }] })} />);
    const pending = screen.getByTestId('batch-pending');
    expect(within(pending).getByText(/session summary/i)).toBeInTheDocument();
  });
});
