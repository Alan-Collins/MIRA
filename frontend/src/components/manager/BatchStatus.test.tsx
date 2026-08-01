import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { BatchStatus, type BatchStatsResponse } from './BatchStatus';

const EMPTY: BatchStatsResponse = { turnaround: [], pending_items: [], summarisation: [] };

function withData(overrides: Partial<BatchStatsResponse> = {}): BatchStatsResponse {
  return { ...EMPTY, ...overrides };
}

describe('BatchStatus', () => {
  it('says batching is idle when no jobs have ever run', () => {
    render(<BatchStatus data={EMPTY} />);
    expect(screen.getByText(/no deferred work/i)).toBeInTheDocument();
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

  it('reports outstanding items so a backlog is visible', () => {
    render(<BatchStatus data={withData({ pending_items: [{ kind: 'session_summary', items: 7 }] })} />);
    expect(screen.getByText(/7/)).toBeInTheDocument();
  });

  it('breaks the summarisation backlog down by session type', () => {
    render(
      <BatchStatus
        data={withData({
          summarisation: [
            { session_kind: 'student', status: 'queued', sessions: 3 },
            { session_kind: 'student', status: 'complete', sessions: 40 },
            { session_kind: 'pair_coder', status: 'failed', sessions: 1 },
          ],
        })}
      />
    );
    // 'student' appears once per status row.
    expect(screen.getAllByText('student')).toHaveLength(2);
    expect(screen.getByText('pair_coder')).toBeInTheDocument();
    // Queued and failed are the actionable states, so they must be labelled.
    expect(screen.getByText(/queued/i)).toBeInTheDocument();
    expect(screen.getByText(/failed/i)).toBeInTheDocument();
  });

  it('flags a p90 approaching the 24h contractual window', () => {
    // The window is what a deployment is exposed to if turnaround degrades;
    // surfacing it is the point of tracking p90 at all.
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

describe('BatchStatus — degraded payloads', () => {
  it('renders rather than crashing when the endpoint returned nothing usable', () => {
    // A reporting panel must not blank the page because one endpoint failed.
    render(<BatchStatus data={{} as BatchStatsResponse} />);
    expect(screen.getByText(/no deferred work/i)).toBeInTheDocument();
  });
});
