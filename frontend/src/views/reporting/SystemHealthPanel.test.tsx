import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SystemHealthPanel } from './SystemHealthPanel';
import type { ReplyDelays, Responsiveness, SystemHealth } from './types';

const RESPONSIVENESS: Responsiveness = {
  measurements: [
    {
      metric: 'run_queue_wait', date: '2026-08-18', dimension: '',
      count: 3, total_ms: 300, max_ms: 200, mean_ms: 100,
      bins: [
        { label: '<50ms', upper_ms: 50, count: 1 },
        { label: '50-100ms', upper_ms: 100, count: 1 },
        { label: '100-200ms', upper_ms: 200, count: 1 },
      ],
    },
    {
      metric: 'run_queue_wait', date: '2026-08-19', dimension: '',
      count: 1, total_ms: 900, max_ms: 900, mean_ms: 900,
      bins: [
        { label: '<50ms', upper_ms: 50, count: 0 },
        { label: '50-100ms', upper_ms: 100, count: 0 },
        { label: '100-200ms', upper_ms: 200, count: 1 },
      ],
    },
  ],
  events: [
    { metric: 'runner_busy', date: '2026-08-18', dimension: '', count: 2 },
    { metric: 'runner_busy', date: '2026-08-19', dimension: '', count: 3 },
  ],
};

const REPLIES: ReplyDelays = {
  total: 3, within_cache_window: 2, within_cache_window_pct: 66.7, cache_window_seconds: 300,
  bins: [
    { label: '<10s', upper_seconds: 10, count: 1 },
    { label: '2-5m', upper_seconds: 300, count: 1 },
    { label: '15-60m', upper_seconds: 3600, count: 1 },
  ],
  by_kind: [{ kind: 'pair_coder', total: 3, within_cache_window: 2, bins: [] }],
};

const HEALTH: SystemHealth = {
  pipelines: [
    {
      pipeline_name: 'learning_evidence_extraction', total: 4, failed: 1, failure_rate: 0.25,
      timed_count: 2, median_ms: 5305, max_ms: 7960,
    },
  ],
  failures: [{ error: '4 validation errors for ExtractedLearningEvidence', count: 1 }],
  retry_burden: [{ attempts: 2, pipeline_status: 'failed', session_count: 1 }],
};

function renderPanel(overrides: Partial<Parameters<typeof SystemHealthPanel>[0]> = {}) {
  render(
    <SystemHealthPanel
      responsiveness={RESPONSIVENESS}
      replyDelays={REPLIES}
      health={HEALTH}
      hideEmpty={false}
      {...overrides}
    />,
  );
}

describe('SystemHealthPanel', () => {
  it('rolls a metric up across dates into one ladder', () => {
    renderPanel();
    // The label also heads the chart below, so scope to the summary table.
    const table = screen.getAllByRole('table')[0];
    const row = within(table).getByText('Code run — queue wait').closest('tr') as HTMLElement;
    const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent);
    // 4 samples, 1200ms total -> 300ms mean, worst 900ms.
    expect(cells).toEqual(['Code run — queue wait', '4', '300ms', '900ms']);
  });

  it('reports mean and worst but never a percentile', () => {
    // The counters are pre-bucketed, so the raw values are gone; a p90 read off
    // the bars would be a number that never happened.
    renderPanel();
    expect(screen.queryByText(/p90/i)).toBeNull();
  });

  it('totals the busy rejections across dates', () => {
    renderPanel();
    const row = screen.getByText('Turned away, runner busy').closest('tr') as HTMLElement;
    expect(row.textContent).toContain('5');
  });

  it('puts the cache-window percentage in the section heading', () => {
    // It is the number the whole measurement exists to produce, so it should
    // not have to be totalled off the bars.
    renderPanel();
    expect(
      screen.getByRole('button', { name: /Reply delays — 66.7% inside the cache window/ }),
    ).toBeInTheDocument();
  });

  it('keeps the CSV export alongside the chart', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Reply delays/ }));
    expect(screen.getByRole('link', { name: /Download the raw gaps as CSV/ })).toHaveAttribute(
      'href',
      '/manager/stats/response-delays.csv',
    );
  });

  it('separates timed runs from the batch rows that carry no duration', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Pipeline health/ }));
    const row = screen.getByText('learning evidence extraction').closest('tr') as HTMLElement;
    const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent);
    // 4 runs, 1 failed, 25%, only 2 timed.
    expect(cells.slice(1, 5)).toEqual(['4', '1', '25%', '2']);
  });

  it('groups failures by their error text', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Pipeline health/ }));
    expect(screen.getByText(/4 validation errors for ExtractedLearningEvidence/)).toBeInTheDocument();
  });

  it('says the counters are empty rather than rendering a blank chart', () => {
    renderPanel({ responsiveness: { measurements: [], events: [] } });
    expect(screen.getByText(/No measurements recorded yet/)).toBeInTheDocument();
  });
});
