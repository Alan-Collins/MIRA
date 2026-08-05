import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { ProgressDots } from './ProgressDots';

describe('ProgressDots', () => {
  const na = { state: 'not_applicable' as const, met_count: 0, total_count: 0 };

  it('renders both signals as separately labelled indicators', () => {
    render(<ProgressDots state="in_progress" completion={{ state: 'partial', met_count: 1, total_count: 3 }} />);
    expect(screen.getByRole('img', { name: /your progress/i })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /completion criteria/i })).toBeInTheDocument();
  });

  it('names each of the three self-reported states', () => {
    const { rerender } = render(<ProgressDots state="not_started" completion={na} />);
    expect(screen.getByRole('img', { name: /your progress.*not started/i })).toBeInTheDocument();

    rerender(<ProgressDots state="in_progress" completion={na} />);
    expect(screen.getByRole('img', { name: /your progress.*in progress/i })).toBeInTheDocument();

    rerender(<ProgressDots state="finished" completion={na} />);
    expect(screen.getByRole('img', { name: /your progress.*marked.*finished/i })).toBeInTheDocument();
  });

  it('fills the self dot in step with the state', () => {
    const { rerender, container } = render(<ProgressDots state="not_started" completion={na} />);
    const selfDot = () => container.querySelector('.progress-dot--self')!;
    expect(selfDot().getAttribute('data-fill')).toBe('empty');

    rerender(<ProgressDots state="in_progress" completion={na} />);
    expect(selfDot().getAttribute('data-fill')).toBe('half');

    rerender(<ProgressDots state="finished" completion={na} />);
    expect(selfDot().getAttribute('data-fill')).toBe('full');
  });

  it('fills the criteria dot from the assessed state', () => {
    const { rerender, container } = render(
      <ProgressDots state="not_started" completion={{ state: 'none', met_count: 0, total_count: 2 }} />,
    );
    const criteriaDot = () => container.querySelector('.progress-dot--criteria')!;
    expect(criteriaDot().getAttribute('data-fill')).toBe('empty');

    rerender(<ProgressDots state="not_started" completion={{ state: 'partial', met_count: 1, total_count: 2 }} />);
    expect(criteriaDot().getAttribute('data-fill')).toBe('half');

    rerender(<ProgressDots state="not_started" completion={{ state: 'met', met_count: 2, total_count: 2 }} />);
    expect(criteriaDot().getAttribute('data-fill')).toBe('full');
  });

  it('reports the met/total count in the criteria label when there are criteria', () => {
    render(<ProgressDots state="not_started" completion={{ state: 'partial', met_count: 1, total_count: 3 }} />);
    expect(screen.getByRole('img', { name: /1 of 3/i })).toBeInTheDocument();
  });

  it('omits the count for exercises assessed without per-criterion detail', () => {
    render(<ProgressDots state="not_started" completion={{ state: 'met', met_count: 0, total_count: 0 }} />);
    const label = screen.getByRole('img', { name: /completion criteria/i }).getAttribute('aria-label')!;
    expect(label).not.toMatch(/0 of 0/);
  });

  it('marks an unassessed exercise as not applicable rather than unmet', () => {
    const { container } = render(<ProgressDots state="finished" completion={na} />);
    const dot = container.querySelector('.progress-dot--criteria')!;
    expect(dot.getAttribute('data-fill')).toBe('none');
    expect(dot.getAttribute('aria-label')).toMatch(/no completion criteria/i);
  });

  it('treats a missing completion payload as not applicable', () => {
    const { container } = render(<ProgressDots state="in_progress" />);
    const dot = container.querySelector('.progress-dot--criteria')!;
    expect(dot.getAttribute('data-fill')).toBe('none');
  });

  it('keeps the two signals independent', () => {
    // A student can finish an exercise whose criteria are unmet, and vice versa;
    // neither dot may follow the other.
    const { container } = render(
      <ProgressDots state="finished" completion={{ state: 'none', met_count: 0, total_count: 2 }} />,
    );
    expect(container.querySelector('.progress-dot--self')!.getAttribute('data-fill')).toBe('full');
    expect(container.querySelector('.progress-dot--criteria')!.getAttribute('data-fill')).toBe('empty');
  });

  describe('hover text', () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => { vi.useRealTimers(); });

    it('shows each dot\'s label half a second after hover, not via a native title', () => {
      const { container } = render(
        <ProgressDots state="in_progress" completion={{ state: 'partial', met_count: 1, total_count: 3 }} />,
      );
      const dot = container.querySelector('.progress-dot--criteria')!;
      // A native title attribute would leave the browser's ~2 s delay in charge.
      expect(dot.getAttribute('title')).toBeNull();

      fireEvent.mouseEnter(dot.parentElement!);
      expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
      act(() => { vi.advanceTimersByTime(500); });
      expect(screen.getByRole('tooltip')).toHaveTextContent(/completion criteria/i);
    });
  });
});
