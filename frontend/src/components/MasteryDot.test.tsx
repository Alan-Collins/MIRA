import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { MasteryDot } from './MasteryDot';

describe('MasteryDot', () => {
  it('draws mastery as a circle, never as a word', () => {
    const { container } = render(<MasteryDot state="mastered" />);
    expect(container.textContent).toBe('');
    expect(container.querySelector('svg circle')).toBeInTheDocument();
  });

  it('carries the state word in the accessible name so the circle is never the only signal', () => {
    render(<MasteryDot state="mastered" />);
    expect(screen.getByRole('img', { name: /mastered/i })).toBeInTheDocument();
  });

  it('fills in step with how far along the state is', () => {
    const { rerender, container } = render(<MasteryDot state="untouched" />);
    const dot = () => container.querySelector('.progress-dot')!;
    expect(dot().getAttribute('data-fill')).toBe('empty');

    rerender(<MasteryDot state="partial" />);
    expect(dot().getAttribute('data-fill')).toBe('half');

    rerender(<MasteryDot state="mastered" />);
    expect(dot().getAttribute('data-fill')).toBe('full');
  });

  it('marks a struggle with its own fill rather than a paler hue', () => {
    // Colour alone must never carry the difference: "needs work" is not "less
    // progress", so it may not borrow the empty dot's geometry.
    const { rerender, container } = render(<MasteryDot state="struggling" />);
    const dot = () => container.querySelector('.progress-dot')!;
    expect(dot().getAttribute('data-fill')).toBe('attention');
    expect(dot().getAttribute('aria-label')).toMatch(/needs work/i);

    rerender(<MasteryDot state="misconception" />);
    expect(dot().getAttribute('data-fill')).toBe('attention');
    expect(dot().getAttribute('aria-label')).toMatch(/needs work/i);
  });

  it('reads an objective with only inconclusive evidence as not started', () => {
    const { container } = render(<MasteryDot state="not_observed" />);
    const dot = container.querySelector('.progress-dot')!;
    expect(dot.getAttribute('data-fill')).toBe('empty');
    expect(dot.getAttribute('aria-label')).toMatch(/not started/i);
  });

  it('shows a criterion carrying an open misconception as needing work', () => {
    // The backend overlays `misconception` onto a criterion with an open ledger
    // entry (defect 11). Before that, a student whose only statement about a
    // criterion was wrong saw a half-filled "In progress" dot — an incorrect
    // statement rendered as partial mastery.
    const { container } = render(<MasteryDot state="misconception" scope="criterion" />);
    const dot = container.querySelector('.progress-dot')!;
    expect(dot.getAttribute('data-fill')).toBe('attention');
    expect(dot.getAttribute('aria-label')).toMatch(/needs work/i);
  });

  it('keeps "not observed" as its own wording on a criterion', () => {
    // A criterion has no `untouched`, so there `not_observed` is the state that
    // carries meaning and must not be relabelled "not started".
    render(<MasteryDot state="not_observed" scope="criterion" />);
    expect(screen.getByRole('img', { name: /not observed/i })).toBeInTheDocument();
  });

  it('shows an opted-out objective as the absent signal, not as unmastered', () => {
    const { container } = render(<MasteryDot state="mastered" optedOut />);
    const dot = container.querySelector('.progress-dot')!;
    expect(dot.getAttribute('data-fill')).toBe('none');
    expect(dot.getAttribute('aria-label')).toMatch(/opted out/i);
  });

  it('falls back to naming an unrecognised state rather than dropping it', () => {
    render(<MasteryDot state="something_new" />);
    expect(screen.getByRole('img', { name: /something_new/i })).toBeInTheDocument();
  });

  describe('hover text', () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => { vi.useRealTimers(); });

    it('explains itself on hover, so the word is a pointer away', () => {
      const { container } = render(<MasteryDot state="partial" />);
      const dot = container.querySelector('.progress-dot')!;
      fireEvent.mouseEnter(dot.parentElement!);
      act(() => { vi.advanceTimersByTime(500); });
      expect(screen.getByRole('tooltip')).toHaveTextContent(/in progress/i);
    });
  });
});
