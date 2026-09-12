import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { OverviewPanel } from './OverviewPanel';
import type { AnalyticsOverview } from './types';

const OVERVIEW: AnalyticsOverview = {
  totals: { session_count: 40, student_count: 12, exercise_count: 5 },
  headline: {
    students_needing_attention: 3,
    never_assessed_students: 1,
    open_misconceptions: 7,
    objectives_with_regressions: 0,
    exercises_mostly_none_demonstrated: 2,
    hidden_tests_passed_without_demonstration: 0,
  },
};

describe('OverviewPanel', () => {
  it('leads with what is wrong right now', () => {
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={vi.fn()} />);
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('Students needing attention')).toBeInTheDocument();
    expect(screen.getByText('Open misconceptions')).toBeInTheDocument();
  });

  it('sends each figure to the section that explains it', async () => {
    const onGoToSection = vi.fn();
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={onGoToSection} />);
    await userEvent.click(screen.getByRole('button', { name: /Students needing attention/ }));
    expect(onGoToSection).toHaveBeenCalledWith('needs-attention');
  });

  // A zero is the good news, and hiding it would make the page look like it had
  // not finished loading.
  it('shows a clean zero rather than dropping the counter', () => {
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={vi.fn()} />);
    const regressions = screen.getByRole('button', { name: /Objectives with regressions/ });
    expect(regressions).toHaveTextContent('0');
    expect(regressions).toHaveAttribute('data-tone', 'clear');
  });

  it('marks the counters that need looking at', () => {
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={vi.fn()} />);
    expect(
      screen.getByRole('button', { name: /Students needing attention/ }),
    ).toHaveAttribute('data-tone', 'attention');
  });

  // "Finished by students who learned nothing measurable" was the reading of a
  // student who demonstrated the idea and surfaced a misconception.
  it('names exercise faults by what the exercise drew out, not by mastery', async () => {
    const onGoToSection = vi.fn();
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={onGoToSection} />);
    expect(screen.queryByText(/without mastery/)).toBeNull();
    expect(screen.queryByText(/learned nothing measurable/)).toBeNull();
    const exercises = screen.getByRole('button', { name: /demonstrated none of the targeted criteria/ });
    expect(exercises).toHaveTextContent('2');
    await userEvent.click(exercises);
    expect(onGoToSection).toHaveBeenCalledWith('engagement');
  });

  it('says what counts as needing attention', () => {
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={vi.fn()} />);
    expect(screen.getByText(/Struggling, an open misconception, a regression, or a week inactive/)).toBeInTheDocument();
  });

  it('keeps the cohort totals as context under the counters', () => {
    render(<OverviewPanel overview={OVERVIEW} onGoToSection={vi.fn()} />);
    expect(screen.getByText(/12 students across 5 exercises and 40 analyzed sessions/)).toBeInTheDocument();
  });

  it('renders before the headline arrives', () => {
    render(
      <OverviewPanel
        overview={{ totals: { session_count: 0, student_count: 0, exercise_count: 0 } }}
        onGoToSection={vi.fn()}
      />,
    );
    expect(screen.getByText(/0 students across/)).toBeInTheDocument();
  });
});
